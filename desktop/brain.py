"""Shaded cortical rotation and live waveform for the activity display."""

from math import cos, pi, sin
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QConicalGradient, QColor, QFont, QPainter, QPainterPath, QPen, QPixmap, QRadialGradient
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
        self.tint = self.frames.copy()
        with QPainter(self.tint) as painter:
            painter.setCompositionMode(QPainter.CompositionMode_SourceIn)
            painter.fillRect(self.tint.rect(), QColor("#006037"))
        self.readings = (None, None)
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
        interval = 33 if active else 50
        if self.pulse.interval() != interval:
            self.pulse.setInterval(interval)

    def _dial(self, p, index):
        p.save()
        accent = QColor("#ff305f" if index else "#00eee9")
        value = self.readings[index]
        halo = QRadialGradient(0, 0, 96)
        halo.setColorAt(0, QColor("#05080c"))
        halo.setColorAt(.74, QColor("#310715" if index else "#023139"))
        halo.setColorAt(1, Qt.transparent)
        p.fillRect(-96, -96, 192, 192, halo)
        p.setBrush(Qt.NoBrush)
        for r in (40, 49, 64, 73, 83):
            p.setPen(QPen(accent.darker(235), .85))
            p.drawEllipse(QPointF(), r, r)
        p.save()
        for i in range(100):
            p.setPen(QPen(accent if i%5 == 0 else accent.darker(190), 1))
            p.drawLine(0, 74, 0, 81 if i%5 == 0 else 77)
            p.rotate(3.6)
        p.restore()
        p.save()
        p.rotate(self.phase * (90 if index else -90)/pi)
        p.setPen(QPen(accent, 2))
        for start in (0, 90, 180, 270):
            p.drawArc(-84, -84, 168, 168, start*16, 38*16)
        p.restore()
        for i in range(40):
            on = value is not None and i < round(value*.4)
            p.setPen(QPen(accent if on else accent.darker(340), 9))
            p.drawArc(-57, -57, 114, 114, (90-i*9)*16, -7*16)
        if index:
            sweep = QConicalGradient(0, 0, -self.phase*360/pi)
            sweep.setColorAt(0, QColor(255, 16, 70, 160))
            sweep.setColorAt(.23, Qt.transparent)
            sweep.setColorAt(1, Qt.transparent)
            p.setPen(Qt.NoPen)
            p.setBrush(sweep)
            p.drawEllipse(QPointF(), 48, 48)
        else:
            p.setPen(QPen(QColor("#fa8636"), 1))
            for i in range(48):
                p.drawLine(0, 41, 0, 46)
                p.rotate(7.5)
        p.setPen(QColor("#ecffff"))
        p.setFont(QFont("Consolas", 16, QFont.Bold))
        p.drawText(QRectF(-45,-22,90,29), Qt.AlignCenter, "--" if value is None else f"{value}%")
        p.setFont(QFont("Consolas", 9))
        p.setPen(accent)
        p.drawText(QRectF(-45,6,90,18), Qt.AlignCenter, "RAM" if index else "CPU")
        p.restore()

    def paintEvent(self, event):
        with QPainter(self) as p:
            p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
            p.translate(self.width()/2, 112)
            sky = QRadialGradient(0, 0, self.width()*.65)
            sky.setColorAt(0, QColor("#00343a"))
            sky.setColorAt(1, QColor("#010305"))
            p.fillRect(-self.width()//2, -112, self.width()+1, 224, sky)
            half = self.width()/2
            if half > 165:
                for index, sign in enumerate((-1, 1)):
                    p.save()
                    p.translate(sign*(half+108)/2, 0)
                    scale = min(1, (half-114)/185)
                    p.scale(scale, scale)
                    self._dial(p, index)
                    p.restore()
                    p.setPen(QPen(QColor("#ff3355" if index else "#00e8e4"), 2))
                    for k in range(11):
                        x = round(sign*(half-9-k*6))
                        p.drawLine(x, -98, x-3, -93)
                    p.setPen(QPen(QColor("#ad5024"), 1))
                    p.drawLine(round(sign*119), 94, round(sign*(half-9)), 94)
                    p.setPen(QPen(QColor("#fa8636"), 3))
                    p.drawPoint(round(sign*(119+(half-128)*(.5+.5*sin(3*self.phase+index)))), 94)
            # The atlas contains 144 depth-rendered views in rotation order.
            index = round(self.phase * 144 / (2*pi)) % 144
            p.save()
            p.setOpacity(.57)
            p.drawPixmap(-96, -96, self.frames, index % 12 * 192, index // 12 * 192, 192, 192)
            p.restore()
            p.save()
            p.setCompositionMode(QPainter.CompositionMode_Plus)
            p.setOpacity(.55)
            p.drawPixmap(-96, -96, self.tint, index % 12 * 192, index // 12 * 192, 192, 192)
            p.restore()
            # Project a rotating set of luminous neural connections inside the cortex.
            p.setCompositionMode(QPainter.CompositionMode_Plus)
            core = QPointF(0, -12)
            for i in range(36):
                a = i*2.4 + self.phase
                y = 39*sin(i*1.73)
                x = (55-abs(y)*.48)*cos(a)
                node = QPointF(x, y-14)
                p.setPen(QPen(QColor(39, 211, 218, 86), .65))
                p.drawLine(core, node)
                light(p, node, 2.3 + sin(a*3), "#ff702c" if i%4 == 0 else "#00fdf1")
            light(p, core, 12 + 3*sin(6*self.phase), "#ff672a")
            p.setCompositionMode(QPainter.CompositionMode_SourceOver)
            self._draw_orbit(p)

    def _draw_orbit(self, p):
        amplitude = 8 if self.busy else 5
        p.setBrush(Qt.NoBrush)
        for layer, color in ((-1, "#007879"), (1, "#32848c"), (0, "#48f9ed")):
            path = QPainterPath()
            for i in range(241):
                point = orbit(i*pi/120, self.phase, layer, amplitude)
                if i:
                    path.lineTo(point)
                else:
                    path.moveTo(point)
            p.setPen(QPen(QColor(0, 209, 191, 27), 6))
            p.drawPath(path)
            p.setPen(QPen(QColor(color), 1.6 if layer == 0 else .85))
            p.drawPath(path)
        for i in range(3):
            angle = self.phase*3 + i*2*pi/3
            light(p, orbit(angle, self.phase, 0, amplitude), 5, "#56ffff")
