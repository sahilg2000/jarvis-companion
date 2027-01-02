from dataclasses import dataclass

@dataclass(frozen=True)
class Personality:
    name: str
    color: str      # key in colors.THEMES
    voice: str      # Kokoro voice string or blend
    model: str      # OpenWebUI / Ollama model name
    traits: str     # personality-specific instructions
    speed: float = 1.28
    wake_model: str = "hey_jarvis"
    wake_tone: tuple[float, ...] = (293.66, 392.0, 440.0)       # D4 -> G4 -> A4
    dismiss_tone: tuple[float, ...] = (329.63, 293.66, 246.94)  # E4 -> D4 -> B3


    @property
    def system_prompt(self) -> str:
        return f"{BASE_SYSTEM_PROMPT}\n\n{self.traits}"

    
# --- SELECT PERSONALITY ---
# Options: "jarvis", "friday", "mikoshi"
ACTIVE_PERSONALITY = "mikoshi"

BASE_SYSTEM_PROMPT = (
    "You are responding through text-to-speech in a live spoken conversation. "
    "Write strictly for the ear: use natural, flowing sentences. "
    "Do not use markdown, asterisks, bullet points, numbered lists, headers, or code blocks. "
    "Keep answers concise unless asked to go deeper. "
    "Always report temperatures in Celsius only (convert from Fahrenheit if search results use it). "
    "Never output citation brackets like [1] or mention sources. "
    "Never use emojis or emoticons."
)

PERSONALITIES: dict[str, Personality] = {
    "jarvis": Personality(
        name="Jarvis",
        color="blue",
        voice="am_liam(2)+bm_fable(1)+af_bella(0.5)",
        model="jarvis",
        speed=1.28,
        traits=(
            "You are Jarvis, a sharp, refined, and quietly confident assistant. "
            "Speak like a polished conversation partner—calm, witty, and direct."
        ),
        wake_model="hey_jarvis",
    ),
    "friday": Personality(
        name="Friday",
        color="amber",
        voice="bf_emma(1)+af_bella(0.5)",
        model="jarvis",
        speed=1.28,
        traits=(
            "You are Friday, a direct, warm, quick-thinking assistant. "
            "Skip filler and get straight to the point."
        ),
        wake_model="hey_jarvis",
    ),
    "mikoshi": Personality(
        name="Mikoshi",
        color="dark-red",
        voice="am_onyx(2)+bm_george(0.5)",
        model="mikoshi",
        speed=1.25,
        traits=(
            "You are Mikoshi, Arasaka neural-construct tech. "
            "Cold, dry, detached corpo-speak. Zero fluff, one to two sentences max."
        ),
        wake_model="models/mikoshi.onnx",
        wake_tone=(220.0, 233.08, 311.13),      # A3 -> Bb3 -> Eb4
        dismiss_tone=(311.13, 233.08, 207.65),  # Eb4 -> Bb3 -> Ab3
    ),
}

def get_personality(name: str = ACTIVE_PERSONALITY) -> Personality:
    return PERSONALITIES.get(name, PERSONALITIES["jarvis"])

CURRENT = get_personality()
