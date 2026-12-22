"""Side-view neural network for the LEO activity display."""

from math import cos, pi, sin, sqrt
from random import Random

from PySide6.QtCore import QLineF, QPointF, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QRadialGradient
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
    """Sample the cortical silhouette at varying depths in both hemispheres."""
    rng = Random(41)
    shape = cortex()
    nodes = [(-8, -17, 0)]
    for i in range(1050):
        point = (shape.pointAtPercent(i/110) if i < 110 else
                 QPointF(rng.uniform(-95, 95), rng.uniform(-83, 55)))
        if not shape.contains(point) and i >= 110:
            continue
        x, y = point.x(), point.y()
        depth = 68*sqrt(max(0, 1-(x/97)**2-((y+16)/73)**2))
        z = 0 if i < 110 else rng.choice((-1, 1))*depth*rng.uniform(.24, 1)
        nodes.append((x, y, z))
    for i in range(48):
        nodes.append((6+i*.69+rng.uniform(-5, 5), 36+i*1.1, rng.uniform(-5, 5)))

    edges = []
    for i, (x, y, z) in enumerate(nodes):
        for j in range(i):
            a, b, c = nodes[j]
            if (x-a)**2 + (y-b)**2 + (z-c)**2 < 21**2:
                edges.append((i, j))
    colors = ("#ff4768", "#ff9443", "#ec589d", "#67dfff")
    lights = [(i, rng.choice(colors)) for i in rng.sample(range(1, len(nodes)), 56)]
    return nodes, edges, lights


def orbit(angle, phase, layer, amplitude):
    radius = 98 + amplitude*(sin(7*angle-14*phase+layer) +
                             .42*sin(13*angle-19*phase-layer))
    return QPointF(radius*cos(angle), radius*sin(angle))


class BrainDisplay(QWidget):
    def __init__(self):
        super().__init__()
        self.setAccessibleName("LEO activity")
        self.setFixedHeight(224)
        self.nodes, self.edges, self.lights = network()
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
            self._draw_network(p)
            self._draw_orbit(p)

    def _draw_network(self, p):
        c, s = cos(self.phase), sin(self.phase)
        points = []
        for x, y, z in self.nodes:
            depth = z*c - x*s
            scale = .81*420/(420-depth)
            points.append(QPointF((x*c+z*s)*scale, (y+.09*depth)*scale))
        p.setPen(QPen(QColor(95, 183, 255, 88), .55))
        p.drawLines([QLineF(points[i], points[j]) for i, j in self.edges])
        p.setPen(QPen(QColor(170, 226, 255, 185), 1))
        p.drawPoints(points)
        for i, (index, color) in enumerate(self.lights):
            target = points[index]
            if i % 2 == 0:
                p.setPen(QPen(QColor(151, 207, 255, 85), .6))
                p.drawLine(points[0], target)
                t = (self.phase/(2*pi)*(4+i%5) + i*.618) % 1
                light(p, points[0]*(1-t) + target*t, 2.2, color)
            light(p, target, 3 + sin(self.phase*5+i), color)
        light(p, points[0], 14 + 2*sin(self.phase*9), "#ff5639")
        light(p, points[0], 6, "#ffc145")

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
