import difflib
import json
import os
import re
import subprocess
import threading
import requests
from bs4 import BeautifulSoup
import ebooklib
from ebooklib import epub
from phrases import COMMANDS, LEVEL_WORDS

BOOKS_DIRS = [
    os.path.expanduser("~/Books"),
    os.path.expanduser("~/Downloads"),
]
STATE_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "epub_state.json")
SPLIT_RE = re.compile(r"(?<=[.!?])\s+")

PCT_RE = re.compile(r"(\d{1,3})\s*(?:%|percent)?")

LEVEL_TARGETS = {
    "volume": (lambda p: ["wpctl", "set-volume", "@DEFAULT_AUDIO_SINK@", f"{p}%"], 0),
    "brightness": (lambda p: ["brightnessctl", "set", f"{p}%"], 1),
}


def _load_state() -> dict:
    if os.path.exists(STATE_FILE):
        with open(STATE_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    return {}


def _save_state(state: dict):
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(state, f, indent=2)


def _list_epubs() -> list[str]:
    found = []
    for base in BOOKS_DIRS:
        if not os.path.isdir(base):
            continue
        for root, _, files in os.walk(base):
            for name in files:
                if name.lower().endswith(".epub"):
                    found.append(os.path.join(root, name))
    return found


def find_book(query: str) -> str | None:
    epubs = _list_epubs()
    if not epubs:
        return None
    if not query:
        return _load_state().get("_last_book") or epubs[0]

    q = query.lower().strip()
    names = {os.path.splitext(os.path.basename(p))[0].lower(): p for p in epubs}
    for name, path in names.items():
        if q in name:
            return path

    matches = difflib.get_close_matches(q, list(names.keys()), n=1, cutoff=0.35)
    return names[matches[0]] if matches else None


def _read_chunk(epub_path: str, count: int = 10) -> list[str]:
    book = epub.read_epub(epub_path)
    sentences = []
    for item in book.get_items_of_type(ebooklib.ITEM_DOCUMENT):
        soup = BeautifulSoup(item.get_content(), "html.parser")
        text = " ".join(p.get_text(" ", strip=True) for p in soup.find_all("p"))
        if text:
            sentences.extend(s.strip() for s in SPLIT_RE.split(text) if s.strip())

    state = _load_state()
    idx = state.get(epub_path, 0)
    chunk = sentences[idx : idx + count]
    state[epub_path] = idx + len(chunk)
    state["_last_book"] = epub_path
    _save_state(state)
    return chunk


def _speak_text(text: str, kokoro_url: str, kokoro_voice: str, clean_fn, play_fn, bridge):
    r = requests.post(
        kokoro_url,
        json={"model": "kokoro", "input": clean_fn(text), "voice": kokoro_voice, "response_format": "wav"},
        timeout=60,
    )
    r.raise_for_status()
    play_fn(r.content, bridge, threading.Event(), [None])


def _set_level(lower: str) -> bool:
    is_volume = any(w in lower for w in LEVEL_WORDS["volume"])
    is_brightness = any(w in lower for w in LEVEL_WORDS["brightness"])
    if not (is_volume or is_brightness):
        return False

    is_up = any(w in lower for w in LEVEL_WORDS["up"])
    is_down = any(w in lower for w in LEVEL_WORDS["down"])
    match = PCT_RE.search(lower)

    if is_up or is_down:
        step = max(1, min(100, int(match.group(1)))) if match else 10
        if is_volume:
            arg = f"{step}%+" if is_up else f"{step}%-"
            cmd = ["wpctl", "set-volume", "@DEFAULT_AUDIO_SINK@", arg]
        else:
            arg = f"+{step}%" if is_up else f"{step}%-"
            cmd = ["brightnessctl", "set", arg]
    elif match:
        pct = max(0 if is_volume else 1, min(100, int(match.group(1))))
        cmd = (
            ["wpctl", "set-volume", "@DEFAULT_AUDIO_SINK@", f"{pct}%"]
            if is_volume
            else ["brightnessctl", "set", f"{pct}%"]
        )
    else:
        return False

    subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return True


def handle_action(lower: str, bridge, kokoro_url: str, kokoro_voice: str, clean_fn, play_fn) -> bool:
    """Return True if a local command handled the utterance."""
    for triggers, cmd in COMMANDS:
        if any(t in lower for t in triggers):
            subprocess.Popen(cmd, start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            print(f"[Launched] {cmd[0]}")
            return True
        
    if _set_level(lower):
        return True

    if lower.startswith("read "):
        query = re.sub(r"^(read)\s+(me\s+)?(the\s+book\s+|my\s+book\s*)?", "", lower).strip()
        if query in ("it", "more", "on", "continue"):
            query = ""
        path = find_book(query)
        if not path:
            print(f"[Book not found] query='{query}'")
            _speak_text("I couldn't find that book.", kokoro_url, kokoro_voice, clean_fn, play_fn, bridge)
            return True

        print(f"[Reading] {os.path.basename(path)}")
        for sentence in _read_chunk(path, count=10):
            _speak_text(sentence, kokoro_url, kokoro_voice, clean_fn, play_fn, bridge)
        return True

    return False
