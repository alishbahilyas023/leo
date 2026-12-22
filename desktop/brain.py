"""Vector brain shared by the desktop HUD and floating launcher."""

from math import sin, pi
from random import Random

from PySide6.QtCore import QPointF, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QPixmap, QRadialGradient
from PySide6.QtWidgets import QWidget


def curve(x, y, *segments):
    path = QPainterPath(QPointF(x, y))
    for segment in segments:
        path.cubicTo(*segment)
    return path


# One hemisphere, reflected across the longitudinal fissure.
OUTLINE = curve(97, 26, (95, 7, 69, 6, 62, 22), (44, 19, 32, 33, 33, 45),
                (15, 50, 10, 66, 15, 79), (2, 94, 10, 116, 25, 120),
                (23, 138, 41, 150, 56, 146), (65, 169, 96, 165, 97, 144),
                (92, 113, 101, 72, 97, 26))
FOLDS = (
    curve(62, 22, (48, 43, 86, 39, 74, 62), (66, 75, 48, 60, 46, 84)),
    curve(33, 45, (48, 42, 56, 51, 54, 59)),
    curve(15, 79, (23, 69, 37, 84, 35, 62)),
    curve(25, 120, (51, 122, 52, 96, 32, 96)),
    curve(56, 146, (48, 121, 81, 135, 82, 113)),
    curve(96, 91, (72, 72, 52, 94, 67, 111)),
    curve(97, 47, (82, 50, 91, 30, 79, 29)),
    curve(96, 139, (86, 128, 72, 137, 73, 146)),
)


def brain_pixmap(size, detailed=False):
    image = QPixmap(size, size)
    image.fill(Qt.transparent)
    rng = Random(41)
    with QPainter(image) as p:
        p.setRenderHint(QPainter.Antialiasing)
        p.scale(size / 200, size / 200)
        p.translate(0, 14)
        for tint in ("#42faff", "#4caaff"):
            p.setBrush(Qt.NoBrush)
            glow = QRadialGradient(57, 86, 92)
            glow.setColorAt(0, QColor("#124569"))
            glow.setColorAt(1, QColor("#031326"))
            p.fillPath(OUTLINE, glow)
            if detailed:
                nodes = [QPointF(rng.uniform(9, 97), rng.uniform(10, 163)) for _ in range(225)]
                nodes = [node for node in nodes if OUTLINE.contains(node)]
                p.setPen(QPen(QColor(109, 222, 255, 85), .45))
                for i, node in enumerate(nodes):
                    for other in nodes[i + 1:]:
                        if (node - other).manhattanLength() < 19:
                            p.drawLine(node, other)
            for width, alpha in ((11, 22), (6, 48), (1.6 if detailed else 4, 250)):
                color = QColor(tint)
                color.setAlpha(alpha)
                p.setPen(QPen(color, width, Qt.SolidLine, Qt.RoundCap))
                for path in (OUTLINE, *FOLDS):
                    p.drawPath(path)
            p.setPen(Qt.NoPen)
            for path in FOLDS:
                pos = path.currentPosition()
                p.setBrush(QColor(64, 226, 255, 80))
                p.drawEllipse(pos, 5, 5)
                p.setBrush(QColor("#deffff"))
                p.drawEllipse(pos, 2.2, 2.2)
            p.translate(200, 0)
            p.scale(-1, 1)
    return image


class BrainDisplay(QWidget):
    def __init__(self):
        super().__init__()
        self.setAccessibleName("LEO activity")
        self.setFixedHeight(224)
        self.art = brain_pixmap(672, detailed=True)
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
        self.phase = (self.phase + (.045 if self.busy else .012)) % (2*pi)
        self.update()

    def set_active(self, active):
        self.busy = active
        self.pulse.setInterval(33 if active else 50)

    def _rings(self, p):
        for radius, speed, color, width in (
            (88, -1, "#217991", 1), (94, 1, "#54efff", 3), (106, -2, "#348aff", 2)
        ):
            p.save()
            p.rotate(self.phase * 180 / pi * speed)
            p.setPen(QPen(QColor(color), width))
            for start, length in ((0, 51), (56, 8), (75, 38), (126, 42)):
                for offset in (0, 180):
                    p.drawArc(-radius, -radius, radius*2, radius*2, (start+offset)*16, length*16)
            p.restore()
        p.save()
        p.setPen(QPen(QColor("#7edaff"), 1))
        for tick in range(90):
            p.drawLine(0, 98, 0, 104 if tick % 5 == 0 else 100)
            p.rotate(4)
        p.restore()

    def _wave(self, p, half):
        # Stylized task activity, independent of microphone input.
        count = max(1, (half-143)//5)
        for i in range(count):
            t = i/count
            envelope = sin(pi*t)**2
            wave = sin(i*.47 + self.phase*5) * sin(i*.19 - self.phase*3)
            height = 1 + round((38 if self.busy else 16)*envelope*abs(wave))
            p.setPen(QPen(QColor("#ffb95e" if self.busy else "#54edff"), 2))
            p.drawLine(126+i*5, -height, 126+i*5, height)

    def paintEvent(self, event):
        with QPainter(self) as p:
            p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
            half = self.width() // 2
            p.translate(half, 112)
            p.setPen(QColor(70, 190, 255, 20))
            for x in range(0, half, 22):
                for sign in (-1, 1):
                    p.drawLine(sign*x, -100, sign*x, 100)
            for y in range(-88, 89, 22):
                p.drawLine(-half, y, half, y)
            glow = QRadialGradient(0, 0, 162)
            glow.setColorAt(0, QColor(0, 192, 255, 135))
            glow.setColorAt(1, Qt.transparent)
            p.fillRect(-half, -112, self.width(), 224, glow)
            for sx in (-1, 1):
                for sy in (-1, 1):
                    p.save()
                    p.scale(sx, sy)
                    p.setPen(QPen(QColor("#53eaff"), 2))
                    p.drawPolyline([QPointF(half-38, 96), QPointF(half-18, 96),
                                    QPointF(half-8, 86), QPointF(half-8, 68)])
                    for n in range(6):
                        p.drawLine(half-50-n*6, 96, half-47-n*6, 90)
                    p.restore()
            self._rings(p)
            for side in (-1, 1):
                p.save()
                p.scale(side, 1)
                self._wave(p, half)
                for sign in (-1, 1):
                    p.save()
                    p.scale(1, sign)
                    p.setPen(QColor("#277893"))
                    p.drawPolyline([QPointF(99, 48), QPointF(130, 48),
                                    QPointF(146, 64), QPointF(half-16, 64)])
                    p.setPen(QPen(QColor("#adfaff"), 3))
                    if half > 164:
                        p.drawPoint(146+round((half-162)*(1+sin(self.phase*3+sign))/2), 64)
                    p.restore()
                p.restore()
            radius = 78 + round(2*sin(self.phase*4))
            p.drawPixmap(-radius, -radius, radius*2, radius*2, self.art)
