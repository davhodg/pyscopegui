# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 davhodg
"""A shape on each trace of a plot, for telling them apart by more than colour.

Shapes rather than dashed lines: a gap in a trace reads as samples that did not
come, and on a signal that moves about the pattern of a dash is lost altogether.
A logic channel has its name beside its lane, and needs none.

A few to a curve, at round places in time, so they travel with the samples as
the plot scrolls instead of sliding along the curve. Each curve's are offset
from the others', or two signals with the same value would cover each other's.
They are where the line is, not where the samples are: a sample every
millisecond would be a solid band of them.
"""

from __future__ import annotations

import math
import weakref

import numpy as np
import pyqtgraph as pg
from pyqtgraph.graphicsItems.ScatterPlotItem import drawSymbol
from PySide6.QtCore import QSettings, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap

from pyscopegui.ui import fonts

SETTING = "appearance/plot_marks"
TEXT = "Shapes on the traces"
TIP = (
    "Put a shape on each analog trace, and beside its name in the channel list, so\n"
    "that traces can be told apart by more than their colour. For every plot, and\n"
    "kept for you on this computer."
)
#: pyqtgraph's names for them. One fewer than there are colours for channels
#: whose instrument has none, so one past the last colour has another shape.
SHAPES = ("o", "s", "t1", "d", "x", "star", "t")
#: At most this many to a curve across the plot, and never fewer than half.
ACROSS = 8
#: How far along to the next one each curve's are, as a share of the distance
#: between two. The golden ratio's, which spreads any number of curves out.
OFFSET = 0.382


def chosen(settings: QSettings | None = None) -> bool:
    return (settings or QSettings()).value(SETTING, False, type=bool)


def choose(on: bool, settings: QSettings | None = None) -> None:
    """Remember it. The plots follow once they draw their channels again."""
    (settings or QSettings()).setValue(SETTING, bool(on))


def shape(index: int) -> str:
    return SHAPES[index % len(SHAPES)]


def size() -> int:
    """How large a shape is, in pixels: it grows with the text."""
    return max(8, fonts.text_height() // 2 + 2)


def places(low: float, high: float, index: int) -> np.ndarray:
    """The times between two where this curve has a shape."""
    if not (math.isfinite(low) and math.isfinite(high)) or high <= low:
        return np.empty(0)
    # A power of two, so a small change of zoom leaves them where they are.
    step = 2.0 ** math.ceil(math.log2((high - low) / ACROSS))
    offset = (index * OFFSET) % 1.0
    first, last = math.ceil(low / step - offset), math.floor(high / step - offset)
    return (np.arange(first, last + 1) + offset) * step


class Marks(pg.ScatterPlotItem):
    """The shapes on one curve. A part of it: moved, hidden and removed with it."""

    def __init__(self, curve: pg.PlotDataItem, index: int) -> None:
        super().__init__(pxMode=True)
        self.setParentItem(curve)
        self.index = index
        # Not kept alive from here: were this the last to hold it, letting go of
        # the shapes would free the curve, which frees its shapes: twice, a crash.
        self._curve = weakref.ref(curve)

    def take_off(self) -> None:
        """Off its curve, which is about to go."""
        if (scene := self.scene()) is not None:
            scene.removeItem(self)
        self.setParentItem(None)

    def show_on(self, low: float, high: float, colour: str) -> None:
        """Put them on the curve as it now is, between these two times."""
        # What the curve was given, not what it draws: that is thinned out.
        curve = self._curve()
        xs, ys = (None, None) if curve is None else (curve.xData, curve.yData)
        if xs is None or not len(xs):
            self.clear()
            return
        low, high = max(low, float(xs[0])), min(high, float(xs[-1]))
        at = places(low, high, self.index)
        if not len(at) and low <= high:
            at = np.array([(low + high) / 2])  # a short stretch still has one
        values = np.interp(at, xs, ys) if len(at) else at
        there = np.isfinite(values)  # none in a gap
        self.setData(
            at[there],
            values[there],
            symbol=shape(self.index),
            size=size(),
            pen=pg.mkPen(colour, width=1.5),
            brush=pg.mkBrush(colour),
        )


def icon(index: int, colour: str) -> QIcon:
    """The shape by itself, for beside the channel's name."""
    side = size() + 6
    picture = QPixmap(side, side)
    picture.fill(Qt.transparent)
    painter = QPainter(picture)
    painter.setRenderHint(QPainter.Antialiasing)
    painter.translate(side / 2, side / 2)
    drawSymbol(painter, shape(index), size(), pg.mkPen(colour), pg.mkBrush(QColor(colour)))
    painter.end()
    return QIcon(picture)
