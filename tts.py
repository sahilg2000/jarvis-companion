import re
import requests

from personality import CURRENT

KOKORO_URL = "http://127.0.0.1:8880/v1/audio/speech"
KOKORO_VOICE = "am_liam(2)+bm_fable(1)+af_bella(0.5)"
KOKORO_SPEED = 1.28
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
