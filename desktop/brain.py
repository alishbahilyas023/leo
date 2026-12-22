"""Side-view neural network for the LEO activity display."""

from math import pi, sin
from random import Random

from PySide6.QtCore import QPointF, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QPixmap, QRadialGradient
from PySide6.QtWidgets import QWidget


def cortex():
    path = QPainterPath(QPointF(-46, 18))
    for segment in (
        (-92, 28, -109, -13, -74, -51),
        (-45, -86, 19, -91, 55, -61),
        (91, -39, 111, 17, 77, 34),
        (73, 55, 48, 62, 26, 48),
        (12, 38, -33, 61, -46, 18),
    ):
        path.cubicTo(*segment)
    return path


def light(p, point, radius, color):
    glow = QRadialGradient(point, radius)
    glow.setColorAt(0, QColor("#fff6ce"))
    glow.setColorAt(.18, QColor(color))
    glow.setColorAt(1, Qt.transparent)
    p.setPen(Qt.NoPen)
    p.setBrush(glow)
    p.drawEllipse(point, radius, radius)


def network():
    """Cache fine filaments once, keeping signal paths for animation."""
    rng = Random(41)
    shape = cortex()
    core = QPointF(-8, -17)
    art = QPixmap(960, 672)
    art.fill(Qt.transparent)
    nodes = [shape.pointAtPercent(i/155) for i in range(155)]
    for _ in range(650):
        point = QPointF(rng.uniform(-95, 95), rng.uniform(-83, 55))
        if shape.contains(point):
            nodes.append(point)
    for i in range(60):
        nodes.append(QPointF(6 + i*.54 + rng.uniform(-5, 5), 36 + i*.89))

    signals = []
    with QPainter(art) as p:
        p.setRenderHint(QPainter.Antialiasing)
        p.scale(3, 3)
        p.translate(160, 112)
        for index, node in enumerate(nodes):
            p.setPen(QPen(QColor(103, 191, 255, rng.randint(45, 115)), .42))
            for other in nodes[index+1:]:
                if (node-other).manhattanLength() < 18:
                    p.drawLine(node, other)
            if index < 155 and index % 3 == 0:
                outer = node * rng.uniform(1.18, 1.58)
                p.setPen(QPen(QColor(118, 180, 217, 95), .55, Qt.DotLine))
                p.drawLine(node, outer)
                p.setPen(QPen(QColor("#6296b5"), .55))
                p.drawEllipse(outer, 1.5, 1.5)
            p.setPen(QPen(QColor(146, 224, 255, 160), .95))
            p.drawPoint(node)
        for i in range(105):
            target = rng.choice(nodes[:-60])
            path = QPainterPath(core if i < 65 else rng.choice(nodes[:-60]))
            path.quadTo(QPointF(rng.uniform(-66, 66), rng.uniform(-65, 43)), target)
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(QColor(138, 205, 255, 80), .48))
            p.drawPath(path)
            if i % 4 == 0:
                signals.append(path)
        for node in rng.sample(nodes, 52):
            color = rng.choice(("#ff4768", "#ff9443", "#ec589d", "#67dfff"))
            light(p, node, rng.uniform(1.8, 4.5), color)
        light(p, core, 19, "#ff5639")
        light(p, core, 8, "#ffc145")
    return art, signals


class BrainDisplay(QWidget):
    def __init__(self):
        super().__init__()
        self.setAccessibleName("LEO activity")
        self.setFixedHeight(224)
        self.art, self.signals = network()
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

    def paintEvent(self, event):
        with QPainter(self) as p:
            p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
            p.translate(self.width()/2, 112)
            sky = QRadialGradient(0, 0, self.width()*.65)
            sky.setColorAt(0, QColor("#071e37"))
            sky.setColorAt(1, QColor("#020c1c"))
            p.fillRect(-self.width()//2, -112, self.width()+1, 224, sky)
            p.drawPixmap(-160, -112, 320, 224, self.art)
            for i, path in enumerate(self.signals):
                t = (self.phase/(2*pi)*(3+i%4) + i*.618) % 1
                point = path.pointAtPercent(t)
                light(p, point, 3.5 if self.busy else 2.3, "#ff9850" if i%3 else "#65dfff")
            light(p, QPointF(-8, -17), 6 + 2*sin(self.phase*9), "#ffb02a")
