import os
import re
import subprocess
import threading
import requests
import shutil
from epub_reader import handle_read
from phrases import COMMANDS, LEVEL_WORDS, STATUS_WORDS

PCT_RE = re.compile(r"(\d{1,3})\s*(?:%|percent)?")


def _run(cmd: list[str]) -> str:
    try:
        return subprocess.check_output(cmd, text=True, stderr=subprocess.DEVNULL, timeout=3).strip()
    except (subprocess.SubprocessError, FileNotFoundError):
        return ""


def _get_volume_status() -> str:
    out = _run(["wpctl", "get-volume", "@DEFAULT_AUDIO_SINK@"])
    if not out:
        return "Volume unavailable."
    pct = round(float(out.split()[1]) * 100)
    return f"Volume is at {pct} percent, muted." if "MUTED" in out else f"Volume is at {pct} percent."


def _get_brightness_status() -> str:
    out = _run(["brightnessctl", "-m"])
    if not out:
        return "Brightness unavailable."
    pct = out.split(",")[3].rstrip("%")
    return f"Brightness is at {pct} percent."


def _get_ram_status() -> str:
    info = {}
    with open("/proc/meminfo", "r", encoding="utf-8") as f:
        for line in f:
            k, v = line.split(":", 1)
            info[k] = int(v.split()[0])
    total = info["MemTotal"] / 1024**2
    used = (info["MemTotal"] - info["MemAvailable"]) / 1024**2
    return f"RAM is {used:.1f} of {total:.1f} gigabytes used."


def _get_disk_status() -> str:
    total, used, _ = shutil.disk_usage("/")
    return f"Storage is {used / 1024**3:.0f} of {total / 1024**3:.0f} gigabytes used."


def _get_cpu_status() -> str:
    load = os.getloadavg()[0]
    return f"CPU load average is {load:.2f}."


def _get_gpu_status() -> str:
    parts = []
    nv = _run([
        "nvidia-smi",
        "--query-gpu=utilization.gpu,memory.used,memory.total,temperature.gpu",
        "--format=csv,noheader,nounits",
    ])
    if nv:
        util, mem_used, mem_total, temp = [x.strip() for x in nv.split(",")]
        parts.append(f"NVIDIA GPU is at {util} percent, {mem_used} of {mem_total} megabytes VRAM, {temp} degrees Celsius.")

    # Intel iGPU (no sudo needed; reads current/max clock from sysfs)
    for card in sorted(os.listdir("/sys/class/drm")):
        cur = f"/sys/class/drm/{card}/gt_cur_freq_mhz"
        mx = f"/sys/class/drm/{card}/gt_max_freq_mhz"
        if os.path.exists(cur) and os.path.exists(mx):
            with open(cur) as fc, open(mx) as fm:
                parts.append(f"Intel GPU is running at {fc.read().strip()} of {fm.read().strip()} megahertz.")
            break

    return " ".join(parts) or "GPU stats unavailable."


def _report_status(lower: str, kokoro_url, kokoro_voice, clean_fn, play_fn, bridge) -> bool:
    if not any(w in lower for w in STATUS_WORDS["ask"]):
        return False

    checks = [
        ("volume", _get_volume_status),
        ("brightness", _get_brightness_status),
        ("ram", _get_ram_status),
        ("disk", _get_disk_status),
        ("cpu", _get_cpu_status),
        ("gpu", _get_gpu_status),
    ]
    is_system = any(w in lower for w in STATUS_WORDS["system"])
    reports = [
        fn() for key, fn in checks
        if is_system or any(w in lower for w in STATUS_WORDS[key])
    ]
    if not reports:
        return False

    msg = " ".join(reports)
    print(f"[Status] {msg}")
    _speak_text(msg, kokoro_url, kokoro_voice, clean_fn, play_fn, bridge)
    return True


def _speak_text(text: str, kokoro_url: str, kokoro_voice: str, clean_fn, play_fn, bridge, stop_event=None):
    if stop_event and stop_event.is_set():
        return
    try:
        r = requests.post(
            kokoro_url,
            json={"model": "kokoro", "input": clean_fn(text), "voice": kokoro_voice, "response_format": "wav"},
            timeout=60,
        )
        r.raise_for_status()
    except Exception as e:
        print(f"[TTS error] {e}")
        return
    if stop_event and stop_event.is_set():
        return
    play_fn(r.content, bridge, stop_event or threading.Event(), [None])

def _set_level(lower: str) -> str | None:
    is_volume = any(w in lower for w in LEVEL_WORDS["volume"])
    is_brightness = any(w in lower for w in LEVEL_WORDS["brightness"])
    if not (is_volume or is_brightness):
        return None

    target = "volume" if is_volume else "brightness"

    is_max = any(w in lower for w in LEVEL_WORDS["max"])
    is_min = any(w in lower for w in LEVEL_WORDS["min"])

    is_up = any(w in lower for w in LEVEL_WORDS["up"])
    is_down = any(w in lower for w in LEVEL_WORDS["down"])

    match = PCT_RE.search(lower)

    if is_max or is_min:
        pct = 100 if is_max else (0 if is_volume else 1)
        cmd = (
            ["wpctl", "set-volume", "@DEFAULT_AUDIO_SINK@", f"{pct}%"]
            if is_volume
            else ["brightnessctl", "set", f"{pct}%"]
        )
        msg = f"Setting {target} to {'maximum' if is_max else 'minimum'}."
    elif is_up or is_down:

        step = max(1, min(100, int(match.group(1)))) if match else 10
        if is_volume:
            arg = f"{step}%+" if is_up else f"{step}%-"
            cmd = ["wpctl", "set-volume", "@DEFAULT_AUDIO_SINK@", arg]
        else:
            arg = f"+{step}%" if is_up else f"{step}%-"
            cmd = ["brightnessctl", "set", arg]
        msg = f"{'Increasing' if is_up else 'Reducing'} {target} by {step} percent."
    elif match:
        pct = max(0 if is_volume else 1, min(100, int(match.group(1))))
        cmd = (
            ["wpctl", "set-volume", "@DEFAULT_AUDIO_SINK@", f"{pct}%"]
            if is_volume
            else ["brightnessctl", "set", f"{pct}%"]
        )
        msg = f"Setting {target} to {pct} percent."
    else:
        return None

    subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return msg



def handle_action(
    lower: str,
    bridge,
    kokoro_url: str,
    kokoro_voice: str,
    clean_fn,
    play_fn,
    stop_event: threading.Event | None = None,
    active_event: threading.Event | None = None,
) -> bool:
    """Return True if a local command handled the utterance."""
    for triggers, cmd in COMMANDS:
        if any(t in lower for t in triggers):
            subprocess.Popen(cmd, start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            msg = f"Opening {cmd[0]}." if len(cmd) == 1 else "Done."
            print(f"[Action] {msg}")
            _speak_text(msg, kokoro_url, kokoro_voice, clean_fn, play_fn, bridge)
            return True

    if _report_status(lower, kokoro_url, kokoro_voice, clean_fn, play_fn, bridge):
        return True

    msg = _set_level(lower)
    if msg:
        print(f"[Action] {msg}")
        _speak_text(msg, kokoro_url, kokoro_voice, clean_fn, play_fn, bridge)
        return True

    if _set_level(lower):
        return True

    if handle_read(
        lower,
        lambda s: _speak_text(s, kokoro_url, kokoro_voice, clean_fn, play_fn, bridge, stop_event),
        stop_event=stop_event,
        active_event=active_event,
    ):
        return True

    return False
