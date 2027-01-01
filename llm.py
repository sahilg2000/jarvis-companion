import json
import os
from typing import Iterator
import requests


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

OWUI_BASE_URL = os.getenv("OWUI_BASE_URL", "http://127.0.0.1:8080").strip().rstrip("/")
OWUI_CHAT_URL = f"{OWUI_BASE_URL}/api/chat/completions"
OWUI_HEALTH_URL = f"{OWUI_BASE_URL}/health"

OWUI_API_KEY = os.getenv("OWUI_API_KEY", "").strip()
if not OWUI_API_KEY:
    print("[Warning] Missing OWUI_API_KEY in .env. AI chat disabled; local commands still work.")


def is_ready(timeout: float = 2.0) -> bool:
    try:
        r = requests.get(OWUI_HEALTH_URL, timeout=timeout)
        return r.status_code < 500
    except requests.RequestException:
        return False


def stream_reply(
    messages: list[dict],
    model: str,
    web_search: bool = False,
    stop_event=None,
) -> Iterator[str]:
    """Yield text deltas from OpenWebUI. Raises RuntimeError with a spoken-friendly message on failure."""
    if not OWUI_API_KEY:
        print("\n[LLM error] Missing OWUI_API_KEY in .env.")
        raise RuntimeError("My AI model isn't connected. Missing API key.")

    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {OWUI_API_KEY}",
    }
    payload = {
        "model": model,
        "messages": messages,
        "stream": True,
        "features": {"web_search": web_search},
    }

    try:
        with requests.post(OWUI_CHAT_URL, headers=headers, json=payload, stream=True, timeout=120) as r:
            r.raise_for_status()
            r.encoding = "utf-8"
            for raw_line in r.iter_lines(decode_unicode=True):
                if stop_event and stop_event.is_set():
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
                if delta:
                    yield delta
    except requests.exceptions.ConnectionError as e:
        print(f"\n[LLM error] Connection refused: {e}")
        raise RuntimeError("My AI model isn't connected right now.")
    except requests.exceptions.HTTPError as e:
        print(f"\n[LLM error] HTTP {e.response.status_code}: {e}")
        if e.response.status_code in (401, 403):
            raise RuntimeError("My API key isn't valid.")
        raise RuntimeError("I couldn't reach the AI model.")
    except Exception as e:
        print(f"\n[LLM error] {e}")
        raise RuntimeError("I couldn't reach OpenWebUI.")
