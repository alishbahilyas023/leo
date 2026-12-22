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
        glow.setColorAt(0, QColor("#0a3541"))
        glow.setColorAt(.55, QColor("#020914"))
        glow.setColorAt(.83, QColor("#06313c"))
        glow.setColorAt(1, QColor("#010409"))
        p.setBrush(glow)
        p.setPen(QPen(QColor("#10737c"), .8))
        p.drawEllipse(QPointF(), 30, 30)
        p.setBrush(Qt.NoBrush)

        def arc(r, start, span, color, width):
            p.setPen(QPen(QColor(color), width))
            p.drawArc(QRectF(-r, -r, 2*r, 2*r), start*16, span*16)

        for angle in (14, 104, 194, 284):
            arc(28, angle, 62, "#36fcf3", 1.4)
        for i in range(24):
            color = "#ff2456" if i in (0, 1, 2, 3, 22, 23) else "#12e2df"
            arc(23.5, i*15+2, 11, color, 3.8)
        arc(19, 0, 360, "#107b8e", .8)
        arc(17, 32, 116, "#53fff7", 1)
        arc(17, 212, 116, "#ff7b39", 1)
        # Custom strokes keep the mark independent of installed fonts.
        p.setPen(QPen(QColor("#edffff"), 2, Qt.SolidLine, Qt.SquareCap, Qt.MiterJoin))
        p.drawPolyline([QPointF(-11,-4), QPointF(-11,4), QPointF(-6,4)])
        p.drawPolyline([QPointF(2,-4), QPointF(-3,-4), QPointF(-3,4), QPointF(2,4)])
        p.drawLine(-3, 0, 1, 0)
        p.drawRoundedRect(QRectF(5,-4,6,8), 2, 2)
    return image
