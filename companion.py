import io
import os
import re
import sys
import time
import json
import wave
import queue
import threading
import subprocess
from collections import deque
import numpy as np
import sounddevice as sd
import requests
from openwakeword.model import Model as OWWModel
from faster_whisper import WhisperModel
from PyQt6.QtWidgets import QApplication

from overlay import Bridge, VoiceOverlay
from phrases import WAKE_MODEL, WAKE_THRESHOLD, END_PHRASES, WEB_TRIGGERS
from actions import handle_action

os.environ.setdefault("QT_QPA_PLATFORM", "xcb")



def _load_env(path: str = ".env"):
    if not os.path.exists(path):
        return
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))

_load_env(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"))

# --- CONFIG ---
OWUI_URL = "http://127.0.0.1:8080/api/chat/completions"

OWUI_API_KEY = os.getenv("OWUI_API_KEY", "").strip()
if not OWUI_API_KEY:
    print("[Warning] Missing OWUI_API_KEY in .env. AI chat disabled; local commands still work.")

OWUI_MODEL = "jarvis"
KOKORO_URL = "http://127.0.0.1:8880/v1/audio/speech"
KOKORO_VOICE = "am_liam(2)+bm_fable(1)+af_bella(0.5)"

VOICE_SYSTEM_PROMPT = (
    "You are responding through text-to-speech in a live spoken conversation. "
    "Write strictly for the ear: use natural, flowing sentences like a podcast host or sharp conversation partner. "
    "Do not use markdown, asterisks, bullet points, numbered lists, headers, or code blocks. "
    "Keep answers concise unless asked to go deeper."
)

SAMPLE_RATE = 16000
CHUNK = 1280  # 80ms frames required by openWakeWord
SILENCE_THRESHOLD = 0.015
SILENCE_SECONDS = 1.6

# Conversation & barge-in settings
FOLLOWUP_SECONDS = 6.0      # Wait this long after reply for a follow-up before sleeping
MAX_HISTORY_MESSAGES = 20   # 10 user + 10 assistant turns
USE_RMS_BARGE_IN = False    # Set True on headphones to interrupt by just speaking
RMS_BARGE_IN_THRESHOLD = 0.045
RMS_BARGE_IN_FRAMES = 4     # ~320ms of speech to trigger RMS barge-in

# Split on sentence-ending punctuation
SENTENCE_END_RE = re.compile(r"(?<=[.!?\n])\s+")

# Use system mic
MIC_NAME = "hw:1,7"

def get_mic_device():
    for i, d in enumerate(sd.query_devices()):
        if d["max_input_channels"] > 0 and MIC_NAME.lower() in d["name"].lower():
            return i
    return None  # fallback to system default

MIC_DEVICE = get_mic_device()


def _clean_for_tts(text: str) -> str:
    """Strip markdown noise and normalize smart punctuation for Kokoro."""
    text = text.replace("\u2019", "'").replace("\u2018", "'")
    text = text.replace("\u201c", '"').replace("\u201d", '"')
    text = text.replace("\u2014", ", ").replace("\u2013", ", ")
    text = re.sub(r"[`*_#]+", "", text)
    return text.strip()


def _parse_wav(wav_bytes: bytes) -> tuple[bytes, int, int, int]:
    """Return (pcm_frames, sample_rate, channels, sample_width)."""
    try:
        with wave.open(io.BytesIO(wav_bytes), "rb") as wf:
            return (
                wf.readframes(wf.getnframes()),
                wf.getframerate(),
                wf.getnchannels(),
                wf.getsampwidth(),
            )
    except wave.Error:
        return wav_bytes[44:], 24000, 1, 2


def _play_wav_with_level(wav_bytes: bytes, bridge: Bridge, stop_event: threading.Event, active_proc: list):
    """Play WAV via ffplay while pacing RMS amplitude updates to real-time playback."""
    if stop_event.is_set() or not wav_bytes:
        return

    pcm_data, sr, ch, sw = _parse_wav(wav_bytes)
    frame_bytes = max(1, ch * sw)
    bytes_per_sec = max(1, sr * frame_bytes)
    chunk_bytes = int(bytes_per_sec * 0.04)  # ~40ms slices
    chunk_bytes -= chunk_bytes % frame_bytes
    chunk_bytes = max(frame_bytes, chunk_bytes)

    proc = subprocess.Popen(
        ["ffplay", "-nodisp", "-autoexit", "-loglevel", "quiet", "-"],
        stdin=subprocess.PIPE,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    active_proc[0] = proc

    def _feed_ffplay():
        try:
            proc.stdin.write(wav_bytes)
            proc.stdin.close()
        except (BrokenPipeError, ValueError, OSError):
            pass

    threading.Thread(target=_feed_ffplay, daemon=True).start()

    try:
        bridge.set_state.emit("speaking")
        start_time = time.monotonic()

        for offset in range(0, len(pcm_data), chunk_bytes):
            if stop_event.is_set() or proc.poll() is not None:
                break

            target_time = start_time + (offset / bytes_per_sec)
            delay = target_time - time.monotonic()
            if delay > 0:
                time.sleep(delay)

            slice_bytes = pcm_data[offset:offset + chunk_bytes]
            if sw == 2:
                samples = np.frombuffer(slice_bytes[: len(slice_bytes) - (len(slice_bytes) % 2)], dtype=np.int16)
                if samples.size:
                    rms = float(np.sqrt(np.mean((samples.astype(np.float32) / 32768.0) ** 2)))
                    bridge.set_level.emit(min(1.0, rms * 5.0))

        while proc.poll() is None and not stop_event.is_set():
            time.sleep(0.03)
    finally:
        bridge.set_level.emit(0.0)
        if stop_event.is_set() and proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=1.0)
            except subprocess.TimeoutExpired:
                proc.kill()
        active_proc[0] = None


def stream_and_speak(history: list, oww: OWWModel, bridge: Bridge) -> tuple[str, bool]:
    """Stream OpenWebUI response, prefetch Kokoro audio per sentence, and allow barge-in."""
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {OWUI_API_KEY}",
    }

    last_msg = history[-1]["content"].lower() if history else ""
    needs_web = any(k in last_msg for k in WEB_TRIGGERS)
    print(f"\n[web_search={needs_web}]")

    messages = [{"role": "system", "content": VOICE_SYSTEM_PROMPT}] + history

    payload = {
        "model": OWUI_MODEL,
        "messages": messages,
        "stream": True,
        "features": {"web_search": needs_web},
    }

    text_queue: queue.Queue = queue.Queue()
    audio_queue: queue.Queue = queue.Queue()
    stop_event = threading.Event()
    done_event = threading.Event()
    active_proc = [None]
    full_reply_parts = []
    interrupted = [False]

    def _synth_worker():
        while not stop_event.is_set():
            try:
                sentence = text_queue.get(timeout=0.1)
            except queue.Empty:
                continue
            if sentence is None:
                audio_queue.put(None)
                break
            cleaned = _clean_for_tts(sentence)
            if not cleaned:
                continue
            try:
                r = requests.post(
                    KOKORO_URL,
                    json={"model": "kokoro", "input": cleaned, "voice": KOKORO_VOICE, "response_format": "wav"},
                    timeout=60,
                )
                r.raise_for_status()
                if not stop_event.is_set():
                    audio_queue.put(r.content)
            except Exception as e:
                print(f"\n[TTS error] {e}")

    def _play_worker():
        while not stop_event.is_set():
            try:
                wav_bytes = audio_queue.get(timeout=0.1)
            except queue.Empty:
                continue
            if wav_bytes is None:
                break
            _play_wav_with_level(wav_bytes, bridge, stop_event, active_proc)
        done_event.set()

    def _barge_in_listener():
        hot_frames = 0
        oww.reset()
        with sd.InputStream(device=MIC_DEVICE, samplerate=SAMPLE_RATE, channels=1, dtype="int16", blocksize=CHUNK) as stream:
            while not done_event.is_set() and not stop_event.is_set():
                audio, _ = stream.read(CHUNK)
                pcm = audio.flatten()
                preds = oww.predict(pcm)
                if preds.get(WAKE_MODEL, 0.0) >= WAKE_THRESHOLD:
                    oww.reset()
                    interrupted[0] = True
                    stop_event.set()
                    print("\n[Interrupted]")
                    break
                if USE_RMS_BARGE_IN:
                    rms = float(np.sqrt(np.mean((pcm.astype(np.float32) / 32768.0) ** 2)))
                    if rms > RMS_BARGE_IN_THRESHOLD:
                        hot_frames += 1
                        if hot_frames >= RMS_BARGE_IN_FRAMES:
                            interrupted[0] = True
                            stop_event.set()
                            print("\n[Interrupted]")
                            break
                    else:
                        hot_frames = 0

    synth_thread = threading.Thread(target=_synth_worker, daemon=True)
    play_thread = threading.Thread(target=_play_worker, daemon=True)
    listen_thread = threading.Thread(target=_barge_in_listener, daemon=True)
    synth_thread.start()
    play_thread.start()
    listen_thread.start()

    if not OWUI_API_KEY:
        print("\n[OpenWebUI error] Missing OWUI_API_KEY in .env.")
        text_queue.put("My AI model isn't connected. Missing API key.")
        text_queue.put(None)
        synth_thread.join()
        play_thread.join()
        done_event.set()
        listen_thread.join(timeout=0.5)
        return "", False

    print("[Jarvis] ", end="", flush=True)
    buffer = ""
    try:
        with requests.post(OWUI_URL, headers=headers, json=payload, stream=True, timeout=120) as r:
            r.raise_for_status()
            r.encoding = "utf-8"
            for raw_line in r.iter_lines(decode_unicode=True):
                if stop_event.is_set():
                    break
                if not raw_line or not raw_line.startswith("data:"):
                    continue
                data_str = raw_line[5:].strip()
                if data_str == "[DONE]":
                    break
                try:
                    data = json.loads(data_str)
                    delta = data["choices"][0]["delta"].get("content", "")
                except (KeyError, IndexError, json.JSONDecodeError):
                    continue
                if not delta:
                    continue

                print(delta, end="", flush=True)
                full_reply_parts.append(delta)
                buffer += delta

                parts = SENTENCE_END_RE.split(buffer)
                if len(parts) > 1:
                    for complete in parts[:-1]:
                        if complete.strip():
                            text_queue.put(complete.strip())
                    buffer = parts[-1]
    except requests.exceptions.ConnectionError as e:
        print(f"\n[OpenWebUI error] Connection refused: {e}")
        if not full_reply_parts:
            text_queue.put("My AI model isn't connected right now.")
    except requests.exceptions.HTTPError as e:
        print(f"\n[OpenWebUI error] HTTP {e.response.status_code}: {e}")
        if not full_reply_parts:
            if e.response.status_code in (401, 403):
                text_queue.put("My API key isn't valid.")
            else:
                text_queue.put("I couldn't reach the AI model.")
    except Exception as e:
        print(f"\n[OpenWebUI error] {e}")
        if not full_reply_parts:
            text_queue.put("I couldn't reach OpenWebUI.")


    print()
    if buffer.strip() and not stop_event.is_set():
        text_queue.put(buffer.strip())

    text_queue.put(None)
    synth_thread.join()
    play_thread.join()
    done_event.set()
    listen_thread.join(timeout=0.5)

    return "".join(full_reply_parts).strip(), interrupted[0]


def record_utterance(bridge: Bridge, wait_timeout: float) -> np.ndarray | None:
    """Record speech until silence. Returns None if no speech started before wait_timeout."""
    recorded = []
    pre_roll = deque(maxlen=6)  # ~480ms before speech crosses threshold
    silent_frames = 0
    max_silent_frames = int((SAMPLE_RATE / CHUNK) * SILENCE_SECONDS)
    wait_frames = int((SAMPLE_RATE / CHUNK) * wait_timeout)
    max_total_frames = int((SAMPLE_RATE / CHUNK) * 15)
    started_speaking = False

    with sd.InputStream(device=MIC_DEVICE, samplerate=SAMPLE_RATE, channels=1, dtype="float32", blocksize=CHUNK) as stream:
        for i in range(max_total_frames):
            audio, _ = stream.read(CHUNK)
            mono = audio.flatten()
            rms = float(np.sqrt(np.mean(mono ** 2)))
            bridge.set_level.emit(min(1.0, rms * 14.0))

            if rms > SILENCE_THRESHOLD:
                if not started_speaking:
                    recorded.extend(pre_roll)
                    pre_roll.clear()
                started_speaking = True
                silent_frames = 0
                recorded.append(mono)
            elif started_speaking:
                recorded.append(mono)
                silent_frames += 1
                if silent_frames >= max_silent_frames:
                    break
            else:
                pre_roll.append(mono)
                if i >= wait_frames:
                    return None

    return np.concatenate(recorded) if recorded else None


def audio_loop(bridge: Bridge):
    print("Loading wake word & Whisper (small.en, int8 CPU)...")
    oww = OWWModel(wakeword_models=[WAKE_MODEL], inference_framework="onnx")
    stt = WhisperModel("small.en", device="cpu", compute_type="int8")
    print(f"Ready. Say '{WAKE_MODEL.replace('_', ' ')}' to activate.")

    read_stop = threading.Event()
    read_active = threading.Event()

    while True:
        # 1. Idle listen for wake word
        triggered = False
        with sd.InputStream(device=MIC_DEVICE, samplerate=SAMPLE_RATE, channels=1, dtype="int16", blocksize=CHUNK) as stream:
            while not triggered:
                audio, _ = stream.read(CHUNK)
                pcm = audio.flatten()
                preds = oww.predict(pcm)
                if preds.get(WAKE_MODEL, 0.0) >= WAKE_THRESHOLD:
                    oww.reset()
                    if read_active.is_set():
                        read_stop.set()
                        print("[Reading interrupted]")
                    triggered = True

        # 2. Active conversation loop
        history = []
        bridge.show_overlay.emit()

        while True:
            bridge.set_state.emit("listening")
            full_audio = record_utterance(bridge, wait_timeout=FOLLOWUP_SECONDS)
            if full_audio is None:
                break

            bridge.set_state.emit("thinking")
            segments, _ = stt.transcribe(full_audio, beam_size=5, vad_filter=True)
            text = " ".join(s.text for s in segments).strip()
            if not text:
                break

            print(f"[You] {text}")
            lower = text.lower().strip(".,!? ")
            if any(phrase in lower for phrase in END_PHRASES):
                read_stop.set()
                print("[Conversation ended]")
                break

            if handle_action(
                lower,
                bridge,
                KOKORO_URL,
                KOKORO_VOICE,
                _clean_for_tts,
                _play_wav_with_level,
                stop_event=read_stop,
                active_event=read_active,
            ):
                if read_active.is_set():
                    break  # Return to wake-word listener so "hey jarvis" interrupts reading
                continue

            history.append({"role": "user", "content": text})
            if len(history) > MAX_HISTORY_MESSAGES:
                history = history[-MAX_HISTORY_MESSAGES:]

            reply, interrupted = stream_and_speak(history, oww, bridge)
            if reply:
                history.append({"role": "assistant", "content": reply})

            if interrupted:
                continue

        if not read_active.is_set():
            bridge.hide_overlay.emit()
        time.sleep(0.3)


if __name__ == "__main__":
    app = QApplication(sys.argv)
    bridge = Bridge()
    overlay = VoiceOverlay(bridge)

    t = threading.Thread(target=audio_loop, args=(bridge,), daemon=True)
    t.start()

    sys.exit(app.exec())
