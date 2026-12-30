# Jarvis Companion

A local, wake-word-activated voice assistant for Linux built with OpenWakeWord, Faster-Whisper, OpenWebUI, and Kokoro TTS. Features a PyQt6 floating orb overlay, local system controls, hardware status readouts, and chapter-level EPUB reading with wake-word barge-in.

## Features

- **Wake-word & streaming voice loop:** Listens locally with `openwakeword` (`hey_jarvis`), transcribes via `faster-whisper` (`small.en`, int8 CPU), streams replies from OpenWebUI, and plays audio with Kokoro TTS (`ffplay`).
- **Interruptible barge-in:** Say the wake word mid-reply or mid-book to stop playback immediately and issue a new command.
- **Local system actions (`phrases.py` / `actions.py`):** Launch apps (`firefox`, `code`), control media (`playerctl`), toggle mute, and adjust volume/brightness by step, percentage, or `max`/`min` with spoken confirmations.
- **System status readouts:** Ask for current volume, brightness, RAM, storage, CPU load, or dual-GPU stats (NVIDIA via `nvidia-smi`, Intel iGPU via `/sys/class/drm`).
- **EPUB reader (`epub_reader.py`):** Scans `~/Books` and `~/Downloads`, skips front matter/short pages via spine inspection, supports `"read <book> chapter <N>"` and `"resume/continue reading"`, and saves sentence-level progress in `epub_state.json`.

## Project Structure

- `companion.py` — Wake-word listener, Whisper STT, OpenWebUI streaming, Kokoro playback, barge-in handling.
- `actions.py` — Local command execution, volume/brightness control, hardware status reporting.
- `epub_reader.py` — EPUB discovery, chapter filtering, background reading thread, progress persistence.
- `phrases.py` — Wake word settings, end phrases, web-search triggers, command/status/level word dictionaries.
- `overlay.py` / `animator.py` / `colors.py` — PyQt6 floating orb UI.

## Setup

1. **Prerequisites:** Linux with PipeWire (`wpctl`), `brightnessctl`, `playerctl`, `ffmpeg`/`ffplay`, a running OpenWebUI instance (`127.0.0.1:8080`) (or other LLM API key for custom configuration), and Kokoro TTS (`127.0.0.1:8880`).
2. **Install Python dependencies:**
   ```bash
   python3 -m venv .venv
   source .venv/bin/activate
   pip install -r requirements.txt
   ```
3. **Configure environment:**
   Copy `.env.example` to `.env` and set your OpenWebUI API key:
   ```env
   OWUI_API_KEY=your_api_key_here
   ```
4. **Adjust hardware/model settings** in `companion.py` if needed (`MIC_NAME`, `OWUI_MODEL`, `KOKORO_VOICE`). For 4 GB VRAM GPUs, use a 3B–4B quantized model (e.g., `qwen2.5:3b`) so inference stays 100% on GPU.

## Usage

```bash
python3 companion.py
```

Say **"hey jarvis"**, then try:
- *"Open Firefox"* / *"Pause music"* / *"Mute audio"*
- *"Increase volume by 20 percent"* / *"Maximum brightness"*
- *"What is my current storage?"* / *"Tell me system performance"*
- *"Read Harry Potter chapter 1"* / *"Resume reading"*
- *"Thanks, bye"* (ends the active conversation)

## Recommended `.gitignore`

```text
.env
.webui_secret_key
epub_state.json
__pycache__/
.venv/
.vscode/
```
