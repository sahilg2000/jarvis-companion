import os
import re
import requests

from personality import CURRENT

KOKORO_BASE_URL = os.getenv("KOKORO_BASE_URL", "http://127.0.0.1:8880").strip().rstrip("/")
KOKORO_URL = f"{KOKORO_BASE_URL}/v1/audio/speech"
_EMOJI_RE = re.compile(
    "["
    "\U0001F300-\U0001FAFF"
    "\U00002600-\U000027BF"
    "\U0001F1E6-\U0001F1FF"
    "\U0000FE0F"
    "\U0000200D"
    "]+",
    flags=re.UNICODE,
)

def _load_env(path: str):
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


def clean_for_tts(text: str) -> str:
    text = text.replace("\u2019", "'").replace("\u2018", "'")
    text = text.replace("\u201c", '"').replace("\u201d", '"')
    text = text.replace("\u2014", ", ").replace("\u2013", ", ")
    text = re.sub(r"[`*_#]+", "", text)
    text = re.sub(r"\[\d+\]", "", text)
    text = _EMOJI_RE.sub("", text)
    return text.strip()


def synthesize(text: str, timeout: int = 60, voice: str = CURRENT.voice, speed: float = CURRENT.speed) -> bytes | None:
    cleaned = clean_for_tts(text)
    if not cleaned:
        return None
    try:
        r = requests.post(
            KOKORO_URL,
            json={"model": "kokoro", 
                    "input": cleaned, 
                    "voice": voice, 
                    "speed": speed, 
                    "response_format": "wav",
                },
            timeout=timeout,
        )
        r.raise_for_status()
        return r.content
    except Exception as e:
        print(f"\n[TTS error] {e}")
        return None
