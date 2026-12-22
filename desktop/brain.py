"""Shaded cortical rotation and live waveform for the activity display."""

from math import cos, pi, sin
from pathlib import Path

from PySide6.QtCore import QPointF, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QPixmap, QRadialGradient
from PySide6.QtWidgets import QWidget


def light(p, point, radius, color):
    glow = QRadialGradient(point, radius)
    glow.setColorAt(0, QColor("#fff6ce"))
    glow.setColorAt(.18, QColor(color))
    glow.setColorAt(1, Qt.transparent)
    p.setPen(Qt.NoPen)
    p.setBrush(glow)
    p.drawEllipse(point, radius, radius)


def orbit(angle, phase, layer, amplitude):
    radius = 98 + amplitude*(sin(7*angle-14*phase+layer) +
                             .42*sin(13*angle-19*phase-layer))
    return QPointF(radius*cos(angle), radius*sin(angle))


class BrainDisplay(QWidget):
    def __init__(self):
        super().__init__()
        self.setAccessibleName("LEO activity")
        self.setFixedHeight(224)
        self.frames = QPixmap(str(Path(__file__).with_name("cortex.png")))
        self.phase = 0.0
        self.busy = False
        self.pulse = QTimer(self, interval=50)
        self.pulse.timeout.connect(self.advance)

    def showEvent(self, event):
        super().showEvent(event)
        self.pulse.start()

    def hideEvent(self, event):
        self.pulse.stop()
        super().hideEvent(event)

    def advance(self):
        self.phase = (self.phase + (.043 if self.busy else .023)) % (2*pi)
        self.update()

    def set_active(self, active):
        self.busy = active
        self.pulse.setInterval(33 if active else 50)

    def paintEvent(self, event):
        with QPainter(self) as p:
            p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
            p.translate(self.width()/2, 112)
            sky = QRadialGradient(0, 0, self.width()*.65)
            sky.setColorAt(0, QColor("#071e37"))
            sky.setColorAt(1, QColor("#020c1c"))
            p.fillRect(-self.width()//2, -112, self.width()+1, 224, sky)
            # The atlas contains 144 depth-rendered views in rotation order.
            index = round(self.phase * 144 / (2*pi)) % 144
            p.drawPixmap(-96, -96, self.frames, index % 12 * 192, index // 12 * 192, 192, 192)
            self._draw_orbit(p)

    def _draw_orbit(self, p):
        amplitude = 8 if self.busy else 5
        p.setBrush(Qt.NoBrush)
        for layer, color in ((-1, "#478aff"), (1, "#9673ff"), (0, "#72ffff")):
            path = QPainterPath()
            for i in range(241):
                point = orbit(i*pi/120, self.phase, layer, amplitude)
                if i:
                    path.lineTo(point)
                else:
                    path.moveTo(point)
            p.setPen(QPen(QColor(35, 143, 255, 42), 6))
            p.drawPath(path)
            p.setPen(QPen(QColor(color), 1.6 if layer == 0 else .85))
            p.drawPath(path)
        for i in range(3):
            angle = self.phase*3 + i*2*pi/3
            light(p, orbit(angle, self.phase, 0, amplitude), 5, "#56ffff")
