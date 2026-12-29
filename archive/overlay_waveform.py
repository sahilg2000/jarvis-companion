# archived centered waveform overlay
# rename to 'overlay.py' for proper import 

import numpy as np
from PyQt6.QtCore import Qt, QTimer, pyqtSignal, QObject
from PyQt6.QtGui import QPainter, QColor, QPen, QLinearGradient
from PyQt6.QtWidgets import QApplication, QWidget


class Bridge(QObject):
    show_overlay = pyqtSignal()
    hide_overlay = pyqtSignal()
    set_state = pyqtSignal(str)     # "listening", "thinking", "speaking"
    set_level = pyqtSignal(float)   # 0.0 -> 1.0 real audio amplitude


class VoiceOverlay(QWidget):
    """Frameless transparent bottom-center crimson waveform overlay."""
    def __init__(self, bridge: Bridge):
        super().__init__()
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowTransparentForInput
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.resize(420, 120)

        screen = QApplication.primaryScreen().geometry()
        self.move((screen.width() - self.width()) // 2, screen.height() - 180)

        self.state = "listening"
        self.level = 0.0
        self.phase = 0.0
        self.bars = [0.05] * 32

        bridge.show_overlay.connect(self.show)
        bridge.hide_overlay.connect(self.hide)
        bridge.set_state.connect(self._update_state)
        bridge.set_level.connect(self._update_level)

        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)
        self.timer.start(33)  # ~30 fps

    def _update_state(self, state):
        self.state = state
        if state == "thinking":
            self.level = 0.0

    def _update_level(self, level):
        self.level = min(1.0, max(0.0, level))

    def _tick(self):
        if not self.isVisible():
            return
        self.phase += 0.20

        if self.state == "thinking":
            pulse = 0.04 + 0.03 * (0.5 + 0.5 * np.sin(self.phase * 0.8))
            for i in range(len(self.bars)):
                self.bars[i] = self.bars[i] * 0.75 + pulse * 0.25
        else:
            target = self.level
            for i in range(len(self.bars)):
                center_weight = 1.0 - abs(i - len(self.bars) / 2) / (len(self.bars) / 2)
                wave = 0.55 + 0.45 * np.sin(self.phase + i * 0.45)
                desired = 0.04 + target * center_weight * wave * 0.96
                self.bars[i] = self.bars[i] * 0.55 + desired * 0.45
            self.level *= 0.85

        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        painter.setBrush(QColor(12, 6, 8, 195))
        painter.setPen(QPen(QColor(255, 30, 50, 120), 1.5))
        painter.drawRoundedRect(10, 15, self.width() - 20, self.height() - 30, 28, 28)

        w = self.width() - 80
        step = w / len(self.bars)
        mid_y = self.height() / 2
        grad = QLinearGradient(0, mid_y - 35, 0, mid_y + 35)
        if self.state == "thinking":
            grad.setColorAt(0.0, QColor(255, 190, 120, 180))
            grad.setColorAt(0.5, QColor(255, 60, 40, 180))
            grad.setColorAt(1.0, QColor(140, 0, 20, 180))
        else:
            grad.setColorAt(0.0, QColor(255, 235, 235))
            grad.setColorAt(0.45, QColor(255, 35, 55))
            grad.setColorAt(1.0, QColor(120, 0, 20))

        painter.setBrush(grad)
        painter.setPen(Qt.PenStyle.NoPen)
        for i, val in enumerate(self.bars):
            bh = max(4.0, val * 62.0)
            x = 40 + i * step
            painter.drawRoundedRect(int(x), int(mid_y - bh / 2), 5, int(bh), 3, 3)
