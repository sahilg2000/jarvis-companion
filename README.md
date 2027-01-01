# Jarvis Companion

A local, wake-word-activated voice assistant for Linux built with OpenWakeWord, Faster-Whisper, OpenWebUI, and Kokoro-FastAPI. Features a PyQt6 floating orb overlay, local system controls, hardware status readouts, Open-Meteo weather lookups, and chapter-level EPUB reading with wake-word barge-in.

## Features

- **Wake-word & streaming voice loop:** Listens locally with `openwakeword` (`hey_jarvis`), transcribes via `faster-whisper` (`small.en`, int8 CPU), streams replies from OpenWebUI, and plays audio with Kokoro TTS (`ffplay`). Includes an `_open_mic()` retry loop for raw ALSA capture devices (e.g., `hw:1,0`).
- **Interruptible barge-in:** Say the wake word mid-reply or mid-book to stop playback immediately and issue a new command.
- **Speech-clean output:** System prompt and `tts.py` strip markdown, emojis/emoticons, and citation brackets, and enforce Celsius-only temperatures.
- **Weather (`weather.py`):** Local Open-Meteo geocoding and forecast lookups (current and tomorrow, Celsius, rain chance, and wind speed) triggered by `WEATHER_WORDS` in `phrases.py`.
- **Local system actions (`phrases.py` / `actions.py`):** Launch apps (`firefox`, `code`), control media (`playerctl`), toggle mute, and adjust volume/brightness by step, percentage, or `max`/`min` with spoken confirmations.
- **System status readouts:** Ask for current volume, brightness, RAM, storage, CPU load, or dual-GPU stats (NVIDIA via `nvidia-smi`, Intel iGPU via `/sys/class/drm`).
- **EPUB reader (`epub_reader.py`):** Scans `~/Books` and `~/Downloads`, skips front matter/short pages via spine inspection, supports `"read <book> chapter <N>"` and `"resume/continue reading"`, and saves sentence-level progress in `epub_state.json`.

## Project Structure

- `companion.py` — Wake-word listener, `_open_mic()` ALSA retry helper, Whisper STT, OpenWebUI streaming, playback, barge-in handling.
- `tts.py` — Kokoro-FastAPI Text-to-Speech config (URL, voice, speed), emoji/citation/markdown cleanup, and synthesis.
- `weather.py` — Open-Meteo geocoding and Celsius forecast lookups.
- `actions.py` — Local command execution, weather dispatch, volume/brightness control, hardware status reporting.
- `epub_reader.py` — EPUB discovery, chapter filtering, background reading thread, progress persistence.
- `phrases.py` — Wake word settings, end phrases, web-search triggers, command/status/level/weather word dictionaries.
- `overlay.py` / `animator.py` / `colors.py` — PyQt6 floating orb UI.

## Setup

1. **Prerequisites:** Linux with PipeWire (`wpctl`), `brightnessctl`, `playerctl`, `ffmpeg`/`ffplay`, `espeak-ng`, a running OpenWebUI instance (`127.0.0.1:8080`) (or other LLM API key for custom configuration), and `remsky/Kokoro-FastAPI` (`127.0.0.1:8880`) for TTS.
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
4. **Adjust hardware/model settings:**
   - In `companion.py`: set `MIC_NAME` (e.g., `"hw:1,0"` for a direct ALSA webcam mic) and `OWUI_MODEL`. For 4 GB VRAM GPUs, use a 3B–4B quantized model (e.g., `qwen2.5:3b`) so inference stays 100% on GPU.
   - In `tts.py`: set `KOKORO_URL`, `KOKORO_VOICE` (supports Kokoro-FastAPI weighted blends like `am_liam(2)+bm_fable(1)+af_bella(0.5)`), and speed.

## Usage

```bash
python3 companion.py
```

Say **"hey jarvis"**, then try:
- *"What's the weather in San Francisco right now?"* / *"Will it rain tomorrow?"*
- *"Open Firefox"* / *"Pause music"* / *"Mute audio"*
- *"Increase volume by 20 percent"* / *"Maximum brightness"*
- *"What is my current storage?"* / *"Tell me system performance"*
- *"Read Harry Potter chapter 1"* / *"Resume reading"*
- *"Thanks, bye"* (ends the active conversation)
Custom phrases and commands can be added in. Taking recommendations for your shortcuts!

## Recommended `.gitignore`

```text
.env
.webui_secret_key
epub_state.json
__pycache__/
.venv/
.vscode/
```

## License

Licensed under the [PolyForm Noncommercial License 1.0.0](https://polyformproject.org/licenses/noncommercial/1.0.0/) — free to use, modify, and share for noncommercial purposes only.

