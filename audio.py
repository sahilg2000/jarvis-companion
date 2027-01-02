import io
import wave
import time
import threading
import subprocess
from collections import deque
import numpy as np
import sounddevice as sd

from overlay import Bridge
from personality import CURRENT
from phrases import WAKE_THRESHOLD

# --- AUDIO CONFIG ---
SAMPLE_RATE = 16000
CHUNK = 1280  # 80ms frames required by openWakeWord
SILENCE_THRESHOLD = 0.015
SILENCE_SECONDS = 1.6

USE_RMS_BARGE_IN = False    # Set True on headphones to interrupt by just speaking
RMS_BARGE_IN_THRESHOLD = 0.045
RMS_BARGE_IN_FRAMES = 4     # ~320ms of speech to trigger RMS barge-in

MIC_NAME = "hw:1,7"


def get_mic_device():
    for i, d in enumerate(sd.query_devices()):
        if d["max_input_channels"] > 0 and MIC_NAME.lower() in d["name"].lower():
            return i
    return None  # fallback to system default


MIC_DEVICE = get_mic_device()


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


def play_wav_with_level(wav_bytes: bytes, bridge: Bridge, stop_event: threading.Event, active_proc: list):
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


def play_chime(kind: str):
    """Play a warm, soft low-mid chime."""
    sr = 44100
    notes = CURRENT.wake_tone if kind == "wake" else CURRENT.dismiss_tone

    note_dur = 0.65
    overlap = 0.070
    total_len = int(sr * (overlap * (len(notes) - 1) + note_dur))
    mix = np.zeros(total_len, dtype=np.float32)

    for i, freq in enumerate(notes):
        start = int(i * overlap * sr)
        n = int(note_dur * sr)
        t = np.linspace(0, note_dur, n, endpoint=False)

        # Gentle 30ms fade-in, smooth fade-out (no sharp transient)
        env = (1.0 - np.exp(-t / 0.030)) * np.exp(-t / 0.120)

        # Pure fundamental + subtle warmth only (no piercing upper harmonics)
        voice = (
            0.70 * np.sin(2 * np.pi * freq * t)
            + 0.15 * np.sin(2 * np.pi * (freq * 1.003) * t)
            + 0.15 * np.sin(2 * np.pi * (freq * 2.0) * t)
        )
        mix[start:start + n] += (voice * env).astype(np.float32)

    peak = np.max(np.abs(mix))
    if peak > 0:
        mix = (mix / peak) * 0.30

    sd.play(mix, samplerate=sr, blocking=False)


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


def wait_for_wake_word(oww, read_active: threading.Event, read_stop: threading.Event):
    """Block until the wake word triggers, interrupting active book reading if needed."""
    oww.reset()
    with sd.InputStream(device=MIC_DEVICE, samplerate=SAMPLE_RATE, channels=1, dtype="int16", blocksize=CHUNK) as stream:
        while True:
            audio, _ = stream.read(CHUNK)
            pcm = audio.flatten()
            preds = oww.predict(pcm)
            if max(preds.values(), default=0.0) >= WAKE_THRESHOLD:
                oww.reset()
                if read_active.is_set():
                    read_stop.set()
                    print("[Reading interrupted]")
                return


def barge_in_listener(
    oww,
    done_event: threading.Event,
    stop_event: threading.Event,
    interrupted: list,
    mute_event: threading.Event | None = None,
):
    """Listen for wake word or optional RMS spike while the assistant is speaking."""
    hot_frames = 0
    oww.reset()
    with sd.InputStream(device=MIC_DEVICE, samplerate=SAMPLE_RATE, channels=1, dtype="int16", blocksize=CHUNK) as stream:
        while not done_event.is_set() and not stop_event.is_set():
            audio, _ = stream.read(CHUNK)
            if mute_event is not None and mute_event.is_set():
                oww.reset()
                hot_frames = 0
                continue
            pcm = audio.flatten()
            preds = oww.predict(pcm)
            if max(preds.values(), default=0.0) >= WAKE_THRESHOLD:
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
