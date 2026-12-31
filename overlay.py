import math
from PyQt6.QtCore import Qt, QTimer, QPointF, pyqtSignal, QObject
from PyQt6.QtGui import QPainter, QPainterPath, QColor, QRadialGradient
from PyQt6.QtWidgets import QApplication, QWidget

from colors import get_theme
from animator import HopAnimator

# --- SELECT COLOR THEME ---
# Options: "blue", "crimson", "emerald", "amber", "violet", "cyan", "evil"
COLOR_THEME = "evil"


class Bridge(QObject):
    show_overlay = pyqtSignal()
    hide_overlay = pyqtSignal()
    set_state = pyqtSignal(str)     # "listening", "thinking", "speaking"
    set_level = pyqtSignal(float)   # 0.0 -> 1.0 real audio amplitude


class VoiceOverlay(QWidget):
    """Frameless transparent bottom-right swirling voice orb overlay."""

    def __init__(self, bridge: Bridge):
        super().__init__()
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowTransparentForInput
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)

        self.canvas_size = 240
        self.resize(self.canvas_size, self.canvas_size)
        self._anchor_bottom_right()

        self.palette = get_theme(COLOR_THEME)
        self.animator = HopAnimator(enter_dur=0.65, exit_dur=0.45)  # slower hop
        self.y_offset = 175.0

        self.y_offset = 140.0
        self.scale = 0.0

        self.state = "listening"
        self.level = 0.0
        self.smooth_level = 0.0
        self.phase = 0.0

        bridge.show_overlay.connect(self._on_show)
        bridge.hide_overlay.connect(self._on_hide)
        bridge.set_state.connect(self._update_state)
        bridge.set_level.connect(self._update_level)

        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)
        self.timer.start(8)  # ~60 fps

    def _anchor_bottom_right(self):
        avail = QApplication.primaryScreen().availableGeometry()
        x = avail.right() - self.width() - 18
        y = avail.bottom() - self.height() + 6
        self.move(x, y)

    def _on_show(self):
        self._anchor_bottom_right()
        self.animator.trigger_enter()
        self.show()

    def _on_hide(self):
        self.animator.trigger_exit()

    def _update_state(self, state: str):
        self.state = state
        if state == "thinking":
            self.level = 0.0

    def _update_level(self, level: float):
        self.level = min(1.0, max(0.0, level))

    def _tick(self):
        if not self.isVisible():
            return

        self.y_offset, self.scale, should_hide = self.animator.step()
        if should_hide:
            self.hide()
            return

        speed = 0.032 if self.state == "thinking" else (0.045 + self.smooth_level * 0.075)
        self.phase += speed

        if self.state == "thinking":
            target = 0.0
        else:
            target = self.level
            self.level *= 0.88

        self.smooth_level = self.smooth_level * 0.72 + target * 0.28
        self.update()

    def paintEvent(self, event):
        if self.scale <= 0.01:
            return

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        cx = self.width() / 2.0
        cy = (self.height() / 2.0) + self.y_offset
        base_r = 52.0               # orb radius

        if self.state == "thinking":
            r = (base_r + 2.0 * math.sin(self.phase * 1.4)) * self.scale
            c = self.palette["thinking"]
            halo_col = QColor(c["halo"])
        else:
            r = (base_r + self.smooth_level * 15.0 + 1.2 * math.sin(self.phase)) * self.scale
            c = self.palette["speaking"]
            glow_alpha = int(55 + self.smooth_level * 85)
            halo_col = QColor(c["halo"].red(), c["halo"].green(), c["halo"].blue(), glow_alpha)

        # Clip at the taskbar edge so it cleanly emerges from behind it
        painter.setClipRect(0, 0, self.width(), self.height())

        # Outer soft ambient glow
        halo_r = r + (34.0 + self.smooth_level * 10.0) * self.scale
        halo = QRadialGradient(QPointF(cx, cy), halo_r)
        hr, hg, hb, ha = halo_col.red(), halo_col.green(), halo_col.blue(), halo_col.alpha()
        halo.setColorAt(0.0,  QColor(hr, hg, hb, int(ha * 0.75)))
        halo.setColorAt(0.58, QColor(hr, hg, hb, int(ha * 0.45)))
        halo.setColorAt(0.76, QColor(hr, hg, hb, int(ha * 0.16)))
        halo.setColorAt(0.90, QColor(hr, hg, hb, int(ha * 0.04)))
        halo.setColorAt(1.0,  QColor(hr, hg, hb, 0))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(halo)
        painter.drawEllipse(QPointF(cx, cy), halo_r, halo_r)


        # Clip inside the orb circle
        orb_path = QPainterPath()
        orb_path.addEllipse(QPointF(cx, cy), r, r)
        painter.setClipPath(orb_path, Qt.ClipOperation.IntersectClip)

        # Base sphere gradient
        bg = QRadialGradient(QPointF(cx - r * 0.2, cy - r * 0.45), r * 1.65)
        bg.setColorAt(0.0, c["base_top"])
        bg.setColorAt(0.58, c["base_mid"])
        bg.setColorAt(1.0, c["base_bot"])
        painter.setBrush(bg)
        painter.drawEllipse(QPointF(cx, cy), r, r)

        # Swirling internal cloud layers
        swirl = r * (0.28 + self.smooth_level * 0.14)
        clouds = [
            (
                cx + math.cos(self.phase * 0.9) * swirl,
                cy + r * 0.42 + math.sin(self.phase * 1.1) * (swirl * 0.65),
                r * 1.05,
                c["cloud_a"],
            ),
            (
                cx - math.sin(self.phase * 0.75) * (swirl * 1.1),
                cy - r * 0.22 + math.cos(self.phase * 0.85) * (swirl * 0.6),
                r * 0.95,
                c["cloud_b"],
            ),
            (
                cx + math.cos(self.phase * 1.3 + 2.1) * (swirl * 0.9),
                cy + r * 0.18 + math.sin(self.phase * 0.95 + 1.4) * (swirl * 0.7),
                r * 0.85,
                c["cloud_c"],
            ),
        ]

        for px, py, pr, col in clouds:
            grad = QRadialGradient(QPointF(px, py), pr)
            grad.setColorAt(0.0, col)
            grad.setColorAt(1.0, QColor(col.red(), col.green(), col.blue(), 0))
            painter.setBrush(grad)
            painter.drawEllipse(QPointF(px, py), pr, pr)

        # Subtle glossy rim highlight
        rim = QRadialGradient(QPointF(cx, cy), r)
        rim.setColorAt(0.84, QColor(255, 255, 255, 0))
        rim.setColorAt(0.96, QColor(255, 255, 255, 70))
        rim.setColorAt(1.0, QColor(255, 255, 255, 110))
        painter.setBrush(rim)
        painter.drawEllipse(QPointF(cx, cy), r, r)
