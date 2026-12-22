"""Resolution-independent artwork for the launcher and desktop window."""

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPen, QPixmap, QRadialGradient


def radar_logo(size):
    image = QPixmap(size, size)
    image.fill(Qt.transparent)
    with QPainter(image) as p:
        p.setRenderHint(QPainter.Antialiasing)
        p.scale(size / 62, size / 62)
        p.translate(31, 31)
        glow = QRadialGradient(0, 0, 30)
        glow.setColorAt(0, QColor("#006087"))
        glow.setColorAt(.55, QColor("#02162b"))
        glow.setColorAt(.83, QColor("#003858"))
        glow.setColorAt(1, QColor("#010409"))
        p.setBrush(glow)
        p.setPen(QPen(QColor("#10737c"), .8))
        p.drawEllipse(QPointF(), 30, 30)
        p.setBrush(Qt.NoBrush)

        def arc(r, start, span, color, width):
            p.setPen(QPen(QColor(color), width))
            p.drawArc(QRectF(-r, -r, 2*r, 2*r), round(start*16), round(span*16))

        # Fine graduations and interrupted bands around the fixed wordmark.
        p.save()
        for i in range(120):
            major = i % 5 == 0
            p.setPen(QPen(QColor("#adffff" if major else "#3694ab"), .42))
            p.drawLine(QPointF(0, 26 if major else 27), QPointF(0, 28))
            p.rotate(3)
        p.restore()
        for angle in range(0, 360, 90):
            arc(29.5, angle+5, 79, "#42f7ff", .55)
            arc(24.4, angle+6, 58, "#0084b6", 3)
            arc(24.4, angle+6, 58, "#48ffff", 1.5)
            arc(24.4, angle+69, 7, "#ceffff", 1.5)
            arc(24.4, angle+79, 4, "#37b2ce", 1.5)
        for i in range(48):
            arc(21.2, i*7.5, 5, "#ffac56" if i%12 < 2 else "#38c1e6", .85)
        arc(19.4, 0, 360, "#207b9e", .4)
        for angle in (0, 120, 240):
            arc(17.4, angle+8, 104, "#00568c", 2.8)
            arc(17.4, angle+8, 104, "#32ecff", .9)
            arc(17.4, angle+38, 44, "#b6ffff", .5)
        arc(14.4, 0, 360, "#187fa3", .4)
        # Custom strokes keep the mark independent of installed fonts.
        p.setPen(QPen(QColor("#edffff"), 2, Qt.SolidLine, Qt.SquareCap, Qt.MiterJoin))
        p.drawPolyline([QPointF(-11,-4), QPointF(-11,4), QPointF(-6,4)])
        p.drawPolyline([QPointF(2,-4), QPointF(-3,-4), QPointF(-3,4), QPointF(2,4)])
        p.drawLine(-3, 0, 1, 0)
        p.drawRoundedRect(QRectF(5,-4,6,8), 2, 2)
    return image
