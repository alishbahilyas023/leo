"""Orbital emblem shared by the floating launcher and window icon."""

from math import cos, radians, sin

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPen, QPixmap, QRadialGradient


def draw_logo(p, size, angle=0, active=False):
    p.save()
    p.setRenderHint(QPainter.Antialiasing)
    p.scale(size / 144, size / 144)
    p.translate(72, 72)
    ink = QColor("#ff8219" if active else "#009ee5")
    bright = QColor("#ffc167" if active else "#65dbff")
    glow = QRadialGradient(0, 0, 72)
    glow.setColorAt(0, QColor("#471903" if active else "#002944"))
    glow.setColorAt(.68, QColor("#100e12"))
    glow.setColorAt(1, QColor(2, 5, 10, 185))
    p.setPen(Qt.NoPen)
    p.setBrush(glow)
    p.drawEllipse(QPointF(), 71, 71)
    p.setBrush(Qt.NoBrush)

    def ring(radius, tilt, squash, segments=1, fraction=1, width=.85):
        p.save()
        p.rotate(tilt)
        p.scale(1, squash)
        bounds = QRectF(-radius, -radius, 2*radius, 2*radius)
        for thickness, alpha in ((width+4, 24), (width+1.5, 58), (width, 240)):
            color = QColor(bright if alpha == 240 else ink)
            color.setAlpha(alpha)
            p.setPen(QPen(color, thickness))
            for i in range(segments):
                start = (i*360/segments + angle) * 16
                p.drawArc(bounds, round(start), round(5760*fraction/segments))
        p.restore()

    ring(68, 56+angle, .74, 20, .7, 1.2)
    ring(69, 56+angle, .68, 4, .85)
    ring(51, -angle, .94, 8, .85, 1.25)
    ring(45, 62-angle, .7+.23*cos(radians(angle)), 1, 1, 1.4)
    ring(43, 62-angle, .7+.23*cos(radians(angle)), 56, .62)
    for radius in (42, 54, 62, 64):
        ring(radius, 12*sin(radians(angle)), .31, width=1.6)
    p.save()
    p.rotate(12*sin(radians(angle)))
    p.scale(1, .31)
    p.rotate(-angle)
    p.setPen(QPen(ink, 1.1))
    for i in range(60):
        p.drawLine(56, 0, 60 if i%5 == 0 else 58, 0)
        p.rotate(6)
    p.restore()
    ring(27, -55+angle, .68, 12, .8, 1.4)
    ring(19, 0, 1)
    ring(12, 0, 1)
    p.setPen(QPen(ink, .6))
    p.setBrush(bright)
    p.rotate(-angle)
    for i in range(10):
        p.drawLine(0, 0, 0, 12)
        p.drawPolygon([QPointF(-4, 13), QPointF(4, 13), QPointF(0, 21)])
        p.rotate(36)
    p.rotate(2*angle+34)
    for i in range(4):
        p.drawPolygon([QPointF(-3, 57), QPointF(3, 57), QPointF(0, 63)])
        p.rotate(90)
    p.drawEllipse(QPointF(), 2, 2)
    p.restore()


def radar_logo(size):
    image = QPixmap(size, size)
    image.fill(Qt.transparent)
    with QPainter(image) as painter:
        draw_logo(painter, size)
    return image
