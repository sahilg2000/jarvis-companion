import difflib
import json
import os
import re
import threading
from bs4 import BeautifulSoup
import ebooklib
from ebooklib import epub

BOOKS_DIRS = [
    os.path.expanduser("~/Books"),
    os.path.expanduser("~/Downloads"),
]
STATE_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "epub_state.json")

SPLIT_RE = re.compile(r"(?<=[.!?])\s+")
SKIP_RE = re.compile(r"(cover|title|copyright|contents|toc|index|dedication|acknowledge|about|also\s*by)", re.I)
CHAPTER_RE = re.compile(r"chapter\s+(\d+)", re.I)
READ_PREFIX_RE = re.compile(
    r"^(?:read|continue(?:\s+reading)?|resume(?:\s+reading)?|keep\s+reading)"
    r"\s*(?:me\s+)?(?:the\s+book\s+|my\s+book\s*)?",
    re.I,
)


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


def _extract_chapters(epub_path: str) -> list[list[str]]:
    book = epub.read_epub(epub_path)
    chapters = []
    for item_id, _ in book.spine:
        item = book.get_item_with_id(item_id)
        if not item or item.get_type() != ebooklib.ITEM_DOCUMENT:
            continue
        name = item.get_name() or ""
        soup = BeautifulSoup(item.get_content(), "html.parser")
        heading = soup.find(["h1", "h2", "h3"])
        heading_text = heading.get_text(" ", strip=True) if heading else ""

        if SKIP_RE.search(name) or SKIP_RE.search(heading_text):
            continue

        paragraphs = [p.get_text(" ", strip=True) for p in soup.find_all("p")]
        text = " ".join(p for p in paragraphs if p)
        if len(text) < 400:
            continue

        sentences = [s.strip() for s in SPLIT_RE.split(text) if s.strip()]
        if sentences:
            chapters.append(sentences)
    return chapters


def _clean_title(path: str) -> str:
    name = os.path.splitext(os.path.basename(path))[0]
    name = re.sub(r"[\[\(\{].*?[\]\)\}]", "", name)
    return re.sub(r"\s+", " ", name).strip(" -_")


def handle_read(
    lower: str,
    speak_fn,
    count: int = 10,
    stop_event: threading.Event | None = None,
    active_event: threading.Event | None = None,
) -> bool:
    """Handle 'read/continue/resume ...' commands in a background thread."""
    m = READ_PREFIX_RE.match(lower)
    if not m:
        return False

    ch_match = CHAPTER_RE.search(lower)
    query = lower[m.end():].strip()
    query = CHAPTER_RE.sub("", query).strip(" ,.")
    if query in ("it", "more", "on", "continue", "reading", ""):
        query = ""

    path = find_book(query)
    if not path:
        print(f"[Book not found] query='{query}'")
        speak_fn("I couldn't find that book.")
        return True

    chapters = _extract_chapters(path)
    if not chapters:
        speak_fn("I couldn't find any chapters in that book.")
        return True

    state = _load_state()
    book_state = state.get(path, {"chapter": 0, "sentence": 0})
    if ch_match:
        ch_idx = max(0, min(len(chapters) - 1, int(ch_match.group(1)) - 1))
        s_idx = 0
    else:
        ch_idx = book_state.get("chapter", 0)
        s_idx = book_state.get("sentence", 0)

    if stop_event:
        stop_event.clear()
    if active_event:
        active_event.set()

    def _reader_worker():
        nonlocal ch_idx, s_idx
        # print(f"[Reading] {os.path.basename(path)} | Ch {ch_idx + 1}, sentence {s_idx + 1}")
        if not (stop_event and stop_event.is_set()):
            speak_fn(f"Now reading {_clean_title(path)}, chapter {ch_idx + 1}.")

        chunk = chapters[ch_idx][s_idx : s_idx + count]
        completed = 0
        try:
            for offset, sentence in enumerate(chunk):
                if stop_event and stop_event.is_set():
                    break
                state[path] = {"chapter": ch_idx, "sentence": s_idx + offset}
                state["_last_book"] = path
                _save_state(state)
                speak_fn(sentence)
                if stop_event and stop_event.is_set():
                    break
                completed += 1
        finally:
            next_s = s_idx + completed
            if next_s >= len(chapters[ch_idx]):
                state[path] = {"chapter": min(ch_idx + 1, len(chapters) - 1), "sentence": 0}
            else:
                state[path] = {"chapter": ch_idx, "sentence": next_s}
            state["_last_book"] = path
            _save_state(state)
            if active_event:
                active_event.clear()

    threading.Thread(target=_reader_worker, daemon=True).start()
    return True
