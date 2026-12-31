# Wake word / activation settings (openWakeWord model name)
WAKE_MODEL = "hey_jarvis"
WAKE_THRESHOLD = 0.55

# Phrases that end the current conversation and return to wake-word listening
END_PHRASES = (
    "nevermind",
    "never mind",
    "that's all",
    "that is all",
    "that'll be all",
    "that will be all",
    "that's it",
    "go to sleep",
    "sleep now",
    "stop listening",
    "stop speaking",
    "stop talking",
    "shut up",
    "be quiet",
    "quiet down",
    "hush",
    "enough",
    "dismiss",
    "dismissed",
    "stand down",
    "cancel",
    "goodbye",
    "good bye",
    "bye",
    "see you later",
    "talk to you later",
    "i'm done",
    "we're done",
)

# Keywords that trigger OpenWebUI single-pass web search
WEB_TRIGGERS = (
    "search",
    "look up",
    "latest",
    "news",
    "weather",
    "whether",
    "current",
    "today",
    "price",
    "who won",
)

COMMANDS = [
    # Apps
    (["open firefox", "launch firefox", "open fire fox", "launch fire fox"],                ["firefox"]),
    (["open vs code", "open vscode", "launch vs code", "launch vscode"],                    ["code"]),

    # Media
    (["pause music", "play music"],                     ["playerctl", "play-pause"]),
    (["next song"],                                     ["playerctl", "next"]),
    (["previous song"],                                 ["playerctl", "previous"]),

    # Audio toggle
    (["mute audio", "unmute audio"],                    ["wpctl", "set-mute", "@DEFAULT_AUDIO_SINK@", "toggle"]),
]

LEVEL_WORDS = {
    "up":         ("up", "turn up", "increase", "raise", "higher", "bump", "louder", "brighter"),
    "down":       ("down", "turn down", "reduce", "decrease", "lower", "drop", "quieter", "softer", "dim", "dimmer"),
    "max":        ("max", "maximum", "full", "all the way up"),
    "min":        ("min", "minimum", "lowest", "all the way down"),
    "volume":     ("volume", "louder", "quieter", "softer"),
    "brightness": ("brightness", "brighter", "dim", "dimmer"),
}


STATUS_WORDS = {
    "ask":        ("what is", "what's", "current", "check", "tell me", "report", "status", "how much", "usage"),
    "volume":     ("volume",),
    "brightness": ("brightness",),
    "ram":        ("ram", "memory"),
    "disk":       ("rom", "disk", "storage"),
    "cpu":        ("cpu", "processor", "load"),
    "gpu":        ("gpu", "graphics"),
    "system":     ("system", "performance", "stats", "specs"),
}

WEATHER_WORDS = {
    "any": (
        "weather", "temperature", "temp", "forecast",
        "rain", "raining", "umbrella", "wind", "windy",
        "humidity", "humid", "snow", "sunny", "cloudy", "storm",
    ),
    "rain": ("rain", "raining", "umbrella"),
    "temp": ("temperature", "temp"),
    "wind": ("wind", "windy"),
    "humidity": ("humidity", "humid"),
    "tomorrow": ("tomorrow",),
}

