
from math import cos, radians, sin
from typing import NamedTuple, Optional

from PyQt6.QtCore import QPointF, Qt
from PyQt6.QtGui import QColor, QPainter, QPaintEvent, QPen
from PyQt6.QtWidgets import QWidget


class PendulumStyle(NamedTuple):
    # Appearance of the pendulum; the values are set in main.py.
    minimum_size: int
    length_ratio: float
    bob_radius: int
    pivot_radius: int
    rod_width: int
    background_color: str
    rod_color: str
    bob_color: str
    rest_line_color: str


class PendulumWidget(QWidget):

    # Draws the digital pendulum at the measured angle.
    def __init__(
        self,
        style: PendulumStyle
    ):

        super().__init__()
        self.pendulum_style = style
        self.angle = 0.0
        self.setMinimumSize(style.minimum_size, style.minimum_size)

    def set_angle(
        self,
        angle: float
    ) -> None:

        # Stores the angle & schedules a repaint.
        self.angle = angle
        self.update()

    def paintEvent(
        self,
        a0: Optional[QPaintEvent]
    ) -> None:

        # Called by Qt whenever the widget is redrawn.
        style = self.pendulum_style
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.fillRect(self.rect(), QColor(style.background_color))

        # The pivot is centred, so that large angles stay visible.
        pivot = QPointF(self.width() / 2, self.height() / 2)
        length = style.length_ratio * min(self.width(), self.height())

        # Zero degrees hangs straight down; positive angles swing to the right.
        theta = radians(self.angle)
        bob = QPointF(
            pivot.x() + length * sin(theta),
            pivot.y() + length * cos(theta)
        )

        # Dashed line at the rest position.
        painter.setPen(QPen(QColor(style.rest_line_color), 1, Qt.PenStyle.DashLine))
        painter.drawLine(pivot, QPointF(pivot.x(), pivot.y() + length))

        # Rod, bob & pivot.
        painter.setPen(QPen(QColor(style.rod_color), style.rod_width))
        painter.drawLine(pivot, bob)

        painter.setBrush(QColor(style.bob_color))
        painter.drawEllipse(bob, style.bob_radius, style.bob_radius)

        painter.setBrush(QColor(style.rod_color))
        painter.drawEllipse(pivot, style.pivot_radius, style.pivot_radius)

        # Current angle in the top left corner.
        painter.drawText(10, 20, f"{self.angle:.2f}°")