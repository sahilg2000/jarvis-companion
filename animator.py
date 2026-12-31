import time


def _ease_out_back(t: float) -> float:
    """Smooth rise with a slight bouncy overshoot."""
    c1 = 1.70158
    c3 = c1 + 1.0
    x = t - 1.0
    return 1.0 + c3 * (x ** 3) + c1 * (x ** 2)


def _ease_in_back(t: float) -> float:
    """Quick anticipate upward, then drop cleanly behind the taskbar."""
    c1 = 1.35
    c3 = c1 + 1.0
    return c3 * (t ** 3) - c1 * (t ** 2)


class HopAnimator:
    """Tracks hop-in / hop-out progress (0.0 = tucked in taskbar, 1.0 = resting)."""

    def __init__(self, enter_dur: float = 0.65, exit_dur: float = 0.45):
        self.enter_dur = enter_dur
        self.exit_dur = exit_dur
        self.mode = "hidden"  # "hidden", "entering", "visible", "exiting"
        self.start_time = 0.0
        self.progress = 0.0

    def trigger_enter(self):
        self.mode = "entering"
        self.start_time = time.monotonic()

    def trigger_exit(self):
        if self.mode in ("hidden", "exiting"):
            return
        self.mode = "exiting"
        self.start_time = time.monotonic()

    def step(self) -> tuple[float, float, bool]:
        """Returns (y_offset_px, scale, should_hide_window)."""
        now = time.monotonic()

        if self.mode == "entering":
            t = min(1.0, (now - self.start_time) / self.enter_dur)
            eased = _ease_out_back(t)
            self.progress = eased
            if t >= 1.0:
                self.mode = "visible"
                self.progress = 1.0
        elif self.mode == "exiting":
            t = min(1.0, (now - self.start_time) / self.exit_dur)
            eased = 1.0 - _ease_in_back(t)
            self.progress = eased
            if t >= 1.0:
                self.mode = "hidden"
                self.progress = 0.0
                return 110.0, 0.0, True
        elif self.mode == "hidden":
            return 110.0, 0.0, True
        else:
            self.progress = 1.0

        # 0.0 -> pushed down behind taskbar edge; 1.0 -> resting center
        y_offset = (1.0 - self.progress) * 95.0
        scale = max(0.05, min(1.12, 0.35 + 0.65 * self.progress))
        return y_offset, scale, False
