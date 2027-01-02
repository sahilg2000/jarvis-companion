import os
import re
import sys
import time
import queue
import threading
import requests
from openwakeword.model import Model as OWWModel
from faster_whisper import WhisperModel
from PyQt6.QtWidgets import QApplication

from overlay import Bridge, VoiceOverlay
from phrases import END_PHRASES, WEB_TRIGGERS
from actions import handle_action
from audio import (
    play_chime,
    play_wav_with_level,
    record_utterance,
    wait_for_wake_word,
    barge_in_listener,
)
from tts import synthesize, KOKORO_URL
from llm import is_ready as llm_is_ready, stream_reply
from personality import CURRENT

os.environ.setdefault("QT_QPA_PLATFORM", "xcb")

# Conversation settings
FOLLOWUP_SECONDS = 6.0      # Wait this long after reply for a follow-up before sleeping
MAX_HISTORY_MESSAGES = 20   # 10 user + 10 assistant turns

# Split on sentence-ending punctuation
SENTENCE_END_RE = re.compile(r"(?<=[.!?\n])\s+")


def _http_ok(url: str, timeout: float = 2.0) -> bool:
    try:
        return requests.get(url, timeout=timeout).status_code < 500
    except requests.RequestException:
        return False


def wait_for_services(timeout: float = 120.0):
    base_kokoro = KOKORO_URL.split("/v1/")[0]
    checks = {
        "OpenWebUI": llm_is_ready,
        "Kokoro TTS": lambda: _http_ok(f"{base_kokoro}/health"),
    }
    pending = set(checks)
    deadline = time.monotonic() + timeout
    print("Waiting for OpenWebUI & Kokoro TTS...")

    while pending and time.monotonic() < deadline:
        for name in list(pending):
            if checks[name]():
                print(f"[OK] {name} ready.")
                pending.remove(name)
        if pending:
            time.sleep(1.0)

    if pending:
        print(f"[Warning] Timed out waiting for: {', '.join(pending)}. Starting anyway.")


def stream_and_speak(history: list, oww: OWWModel, bridge: Bridge) -> tuple[str, bool]:
    """Stream LLM response, prefetch Kokoro audio per sentence, and allow barge-in."""
    last_msg = history[-1]["content"].lower() if history else ""
    needs_web = any(k in last_msg for k in WEB_TRIGGERS)
    print(f"\n[web_search={needs_web}]")

    messages = [{"role": "system", "content": CURRENT.system_prompt}] + history

    text_queue: queue.Queue = queue.Queue()
    audio_queue: queue.Queue = queue.Queue()
    stop_event = threading.Event()
    done_event = threading.Event()
    speaking_self_name = threading.Event()
    active_proc = [None]
    full_reply_parts = []
    interrupted = [False]
    self_name = CURRENT.name.lower()

    def _synth_worker():
        while not stop_event.is_set():
            try:
                sentence = text_queue.get(timeout=0.1)
            except queue.Empty:
                continue
            if sentence is None:
                audio_queue.put(None)
                break
            wav = synthesize(sentence)
            if wav and not stop_event.is_set():
                has_self_name = self_name in sentence.lower()
                audio_queue.put((wav, has_self_name))

    def _play_worker():
        while not stop_event.is_set():
            try:
                item = audio_queue.get(timeout=0.1)
            except queue.Empty:
                continue
            if item is None:
                break
            wav_bytes, has_self_name = item
            if has_self_name:
                speaking_self_name.set()
            else:
                speaking_self_name.clear()
            play_wav_with_level(wav_bytes, bridge, stop_event, active_proc)
            speaking_self_name.clear()
        done_event.set()

    synth_thread = threading.Thread(target=_synth_worker, daemon=True)
    play_thread = threading.Thread(target=_play_worker, daemon=True)
    listen_thread = threading.Thread(
        target=barge_in_listener,
        args=(oww, done_event, stop_event, interrupted, speaking_self_name),
        daemon=True,
    )
    synth_thread.start()
    play_thread.start()
    listen_thread.start()

    print(f"[{CURRENT.name}] ", end="", flush=True)
    buffer = ""
    try:
        for delta in stream_reply(messages, CURRENT.model, web_search=needs_web, stop_event=stop_event):
            print(delta, end="", flush=True)
            full_reply_parts.append(delta)
            buffer += delta

            parts = SENTENCE_END_RE.split(buffer)
            if len(parts) > 1:
                for complete in parts[:-1]:
                    if complete.strip():
                        text_queue.put(complete.strip())
                buffer = parts[-1]
    except RuntimeError as e:
        if not full_reply_parts:
            text_queue.put(str(e))

    print()
    if buffer.strip() and not stop_event.is_set():
        text_queue.put(buffer.strip())

    text_queue.put(None)
    synth_thread.join()
    play_thread.join()
    done_event.set()
    listen_thread.join(timeout=0.5)

    return "".join(full_reply_parts).strip(), interrupted[0]


def audio_loop(bridge: Bridge):
    print("Loading wake word & Whisper (small.en, int8 CPU)...")
    wake_model = CURRENT.wake_model
    oww = OWWModel(wakeword_models=[wake_model], inference_framework="onnx")
    stt = WhisperModel("small.en", device="cpu", compute_type="int8")
    wait_for_services()

    wake_label = wake_model.split("/")[-1].removesuffix(".onnx").replace("_", " ")
    print(f"Ready. Say '{wake_label}' to activate.")

    read_stop = threading.Event()
    read_active = threading.Event()

    while True:
        # 1. Idle listen for wake word
        wait_for_wake_word(oww, read_active, read_stop)

        # 2. Active conversation loop
        play_chime("wake")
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
                play_wav_with_level,
                stop_event=read_stop,
                active_event=read_active,
            ):
                if read_active.is_set():
                    break  # Return to wake-word listener so wake word interrupts reading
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
            play_chime("dismiss")
            bridge.hide_overlay.emit()
        time.sleep(0.3)


if __name__ == "__main__":
    app = QApplication(sys.argv)
    bridge = Bridge()
    overlay = VoiceOverlay(bridge)

    t = threading.Thread(target=audio_loop, args=(bridge,), daemon=True)
    t.start()

    sys.exit(app.exec())
