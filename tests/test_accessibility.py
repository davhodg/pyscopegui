# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 davhodg
"""The window without a mouse, and with a screen reader: see ACCESSIBILITY.md.

A new control without a name fails here, and is named where it is made: a
tooltip is not a name, and nor is the hint in an empty box.
"""

import itertools

import pytest
from PySide6.QtCore import QPoint, QRect, Qt
from PySide6.QtGui import QAccessible, QContextMenuEvent, QFont
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (
    QAbstractButton,
    QAbstractItemView,
    QAbstractSlider,
    QAbstractSpinBox,
    QComboBox,
    QDialog,
    QLineEdit,
    QPlainTextEdit,
    QScrollBar,
    QTabBar,
    QTextEdit,
    QWidget,
)

from pyscopegui import backends
from pyscopegui.core.triggers import KINDS, PROTOCOL, Condition
from pyscopegui.ui import decode_dialog, help_menu
from pyscopegui.ui.can_dialog import CanDialog
from pyscopegui.ui.console_view import ConsoleView
from pyscopegui.ui.import_dialog import ImportDialog
from pyscopegui.ui.maths_dialog import MathsDialog
from pyscopegui.ui.pane_bar import PaneBar
from pyscopegui.ui.trigger_dialog import TriggerDialog

CONTROLS = (
    QAbstractButton,
    QAbstractItemView,
    QAbstractSlider,
    QAbstractSpinBox,
    QComboBox,
    QLineEdit,
    QPlainTextEdit,
    QTabBar,
    QTextEdit,
)


def part_of_another(widget) -> bool:
    """The box inside a drop-down, the list it opens, a header, Qt's own buttons."""
    above = widget.parentWidget()
    return (
        isinstance(widget, QScrollBar)
        or isinstance(above, QAbstractItemView | QAbstractSpinBox | QComboBox | QLineEdit)
        or (above is not None and above.inherits("QComboBoxPrivateContainer"))
        or widget.objectName().startswith("qt_")
    )


def controls(root: QWidget) -> list[QWidget]:
    found = [root, *root.findChildren(QWidget)]
    return [c for c in found if isinstance(c, CONTROLS) and not part_of_another(c)]


def name_of(widget) -> str:
    return QAccessible.queryAccessibleInterface(widget).text(QAccessible.Name).strip()


def nameless(root: QWidget) -> list[tuple[str, str]]:
    """Those with no name, or one that is a sign and not a word."""
    return [
        (type(c).__name__, c.toolTip()[:40])
        for c in controls(root)
        if not any(letter.isalnum() for letter in name_of(c))
    ]


def keeps_tab(root: QWidget) -> list[str]:
    """Tables that Tab goes round and round in, rather than leaves."""
    return [
        name_of(c)
        for c in controls(root)
        if isinstance(c, QAbstractItemView) and c.tabKeyNavigation()
    ]


def table_of(widget: QWidget) -> QWidget | None:
    """The table a control is in a cell of."""
    above = widget.parentWidget()
    while above is not None and not isinstance(above, QAbstractItemView):
        above = above.parentWidget()
    return above


def goes_back(root: QWidget) -> list[str]:
    """Where Tab goes up, or back along a row, to something it should have met first."""
    wanted = set(controls(root))
    chain, at = [], root.nextInFocusChain()
    while at is not root:
        if at in wanted and at.focusPolicy() & Qt.TabFocus:
            if at.isVisibleTo(root) and at.isEnabledTo(root):
                chain.append(at)
        at = at.nextInFocusChain()
    # A dialog starts where its focus is, and Tab goes round from there.
    if isinstance(root, QDialog) and root.focusWidget() in chain:
        start = chain.index(root.focusWidget())
        chain = chain[start:] + chain[:start]

    def place(widget) -> QRect:
        widget = table_of(widget) or widget  # a box in a cell may be scrolled out of sight
        return QRect(widget.mapTo(root, QPoint(0, 0)), widget.size())

    wrong = []
    for before, after in itertools.pairwise(chain):
        a, b = place(before), place(after)
        above = b.bottom() < a.top() and b.left() < a.right()
        same_row = (
            a.top() <= b.center().y() <= a.bottom() or b.top() <= a.center().y() <= b.bottom()
        )
        if above or (same_row and b.right() <= a.left()):
            wrong.append(f"{name_of(before)} -> {name_of(after)}")
    return wrong


def shown(app, widget: QWidget) -> QWidget:
    widget.show()
    for _ in range(3):
        app.processEvents()
    return widget


# --- every control has a name, and Tab goes through them ------------------------------------------
def test_every_control_in_every_pane_has_a_name(window):
    for kind in window.panes.kinds:
        if window.panes.view(kind) is None:
            window.panes.add(kind)
    for root in (window, *(window.panes.view(kind) for kind in window.panes.kinds)):
        assert controls(root) or root is window, "it was looked at"
        assert not nameless(root)
        assert not keeps_tab(root)


@pytest.mark.parametrize("kind", backends.names())
def test_every_setting_of_every_instrument_has_a_name(window, app, kind):
    window.add_instrument(kind)
    app.processEvents()
    assert not nameless(window.instrument_view)
    if window.instrument_view.tabs is not None:
        names = [c.accessibleName() for c in window.instrument_view.controls.values()]
        assert len(names) == len(set(names)), "and says which channel it is of"


def test_the_window_s_own_rows_are_gone_through_as_they_are_on_screen(app, window):
    for kind in window.panes.kinds:
        if window.panes.view(kind) is None:
            window.panes.add(kind)
        assert not goes_back(shown(app, window.panes.view(kind))), kind
    assert not goes_back(window.trigger_bar)


ANALOG = [("demo:A", "A"), ("demo:B", "B")]
LOGIC = [(f"demo:D{i}", f"D{i}", False) for i in range(3)]
VOLTS = [("A", "A", True), ("B", "B", True)]
BUSES = [("demo:CAN", "CAN on A", "can")]


def imported(tmp_path):
    path = tmp_path / "a.csv"
    path.write_text("time,v\n0,1\n1,2\n2,3\n", encoding="utf-8")
    return ImportDialog(path)


DIALOGS = {
    "maths": lambda _w, _p: MathsDialog(ANALOG, "demo:A"),
    "can": lambda _w, _p: CanDialog("A", "A", True),
    "uart on analog": lambda _w, _p: decode_dialog.UartDialog(VOLTS, "A"),
    "spi on analog": lambda _w, _p: decode_dialog.SpiDialog(VOLTS, "A"),
    "i2c on analog": lambda _w, _p: decode_dialog.I2cDialog(VOLTS, "A"),
    "parallel on analog": lambda _w, _p: decode_dialog.ParallelDialog(VOLTS, "A"),
    "uart": lambda _w, _p: decode_dialog.UartDialog(LOGIC, "demo:D0"),
    "spi": lambda _w, _p: decode_dialog.SpiDialog(LOGIC, "demo:D0"),
    "i2c": lambda _w, _p: decode_dialog.I2cDialog(LOGIC, "demo:D0"),
    "parallel": lambda _w, _p: decode_dialog.ParallelDialog(LOGIC, "demo:D0"),
    "import": lambda _w, path: imported(path),
    "manual": lambda _w, _p: help_menu.ManualDialog(None),
    "licences": lambda w, _p: help_menu.LicenceDialog(w),
    "about": lambda w, _p: help_menu.AboutDialog(w),
} | {
    f"trigger {kind}": lambda _w, _p, k=kind: TriggerDialog(
        Condition(kind=k), ANALOG, buses=BUSES if k == PROTOCOL else ()
    )
    for kind in KINDS
}


@pytest.mark.parametrize("kind", DIALOGS)
def test_a_dialog_is_named_and_gone_through_in_order(app, window, tmp_path, kind):
    dialog = shown(app, DIALOGS[kind](window, tmp_path))
    assert controls(dialog)
    assert not nameless(dialog)
    assert not keeps_tab(dialog)
    assert not goes_back(dialog)
    dialog.close()


def test_the_keyboard_can_leave_the_console(app, window):
    view = shown(app, ConsoleView({}, window.ctx))
    view.activateWindow()
    typed = view.input
    typed.setFocus()
    QTest.keyClick(typed, Qt.Key_Tab)
    assert not typed.text() and view.focusWidget() is not typed, "nothing to indent: it moves on"
    typed.setFocus()
    typed.setText("x")
    QTest.keyClick(typed, Qt.Key_Tab)
    assert typed.text() != "x" and view.focusWidget() is typed, "indents"
    QTest.keyClick(typed, Qt.Key_Backtab)
    assert view.focusWidget() is not typed
    view.close()


@pytest.fixture
def plot(app, window):
    """A fifth of a second of the demo, stopped, with two cursors on it."""
    window.set_mode("auto")
    window.instrument._started -= 0.2
    window.instrument._tick()
    window.set_mode("stop")
    window.scope.redraw()
    window.scope.cursors.setCurrentIndex(2)
    window.scope.analog.setXRange(0.0, 0.1, padding=0)
    window.scope.set_cursor(0, 0.02)
    window.scope.set_cursor(1, 0.08)
    return window.scope


# --- what needed a mouse --------------------------------------------------------------------------
def test_pin_and_detach_are_reached_with_the_keyboard(app):
    bar = shown(app, PaneBar())
    asked = []
    bar.detach_requested.connect(lambda: asked.append(1))
    for button in (bar.pin, bar.move_button):
        assert button.focusPolicy() == Qt.TabFocus, "and a click does not take the focus"
    QTest.keyClick(bar.move_button, Qt.Key_Space)
    assert asked == [1]
    bar.close()


def test_delete_takes_out_the_instrument_chosen(window):
    window.add_instrument("rigol1000z")
    tabs = window.instrument_view.instruments
    assert window.chosen == "rigol1000z"
    QTest.keyClick(tabs, Qt.Key_Delete)
    assert "rigol1000z" not in window.added and window.chosen == "demo"
    QTest.keyClick(tabs, Qt.Key_Delete)
    assert window.added == []
    QTest.keyClick(tabs, Qt.Key_Delete)  # nothing left to take out


def test_a_tab_s_menu_takes_out_its_instrument(app, window, monkeypatch):
    window.add_instrument("rigol1000z")
    tabs = window.instrument_view.instruments
    asked = []

    class Menu:
        def __init__(self, index):
            asked.append(index)

        def exec(self, _at):
            pass

        def deleteLater(self):
            pass

    made = tabs.menu
    monkeypatch.setattr(tabs, "menu", Menu)
    over_the_first = tabs.tabRect(0).center()
    for reason in (QContextMenuEvent.Keyboard, QContextMenuEvent.Mouse):
        at = tabs.mapToGlobal(over_the_first)
        app.sendEvent(tabs, QContextMenuEvent(reason, over_the_first, at))
    assert asked == [1, 0], "the one chosen, from the keyboard, and the one under the mouse"
    (action,) = made(1).actions()
    assert action.text().startswith("Remove ")
    action.trigger()
    assert window.added == ["demo"]


def test_enter_on_a_channel_brings_up_its_settings(plot):
    channels = plot.channel_list
    picked = []
    channels.picked.connect(picked.append)
    channels.itemActivated.emit(channels._items["demo:B"], 0)
    assert picked == ["demo:B"]


def test_the_menu_key_is_about_the_channel_chosen(app, plot):
    channels = plot.channel_list
    asked = []
    channels.customContextMenuRequested.disconnect()
    channels.customContextMenuRequested.connect(lambda at: asked.append(channels.itemAt(at)))
    for item in channels._items.values():
        channels.setCurrentItem(item)
        # Where Qt says it is for the Menu key.
        at = channels.inputMethodQuery(Qt.ImCursorRectangle).center()
        where = channels.mapToGlobal(at)
        app.sendEvent(channels, QContextMenuEvent(QContextMenuEvent.Keyboard, at, where))
        assert asked.pop() is item


# --- the cursors ----------------------------------------------------------------------------------
def test_the_cursors_move_from_the_keyboard_on_either_plot(plot):
    (low, high), _y = plot.analog.getViewBox().viewRange()
    hundredth = (high - low) / 100
    QTest.keyClick(plot.analog, Qt.Key_Right)
    assert plot.cursor_time(0) == pytest.approx(0.02 + hundredth)
    QTest.keyClick(plot.digital, Qt.Key_Left, Qt.ShiftModifier)
    assert plot.cursor_time(0) == pytest.approx(0.02 - 9 * hundredth)
    QTest.keyClick(plot.analog, Qt.Key_2)
    QTest.keyClick(plot.analog, Qt.Key_Left)
    assert plot.cursor_time(1) == pytest.approx(0.08 - hundredth)
    for _ in range(12):
        QTest.keyClick(plot.analog, Qt.Key_Right, Qt.ShiftModifier)
    assert plot.cursor_time(1) == pytest.approx(high), "it stays where it can be seen"


def test_ctrl_moves_a_cursor_a_sample_at_a_time(plot):
    unit = plot.session.units["demo"]
    record, origin = unit.capture.records["A"], plot.origin_of("demo")

    def sample():
        return (plot.cursor_time(0) + origin) * record.rate

    plot.set_cursor(0, 0.0200003)
    began = sample()
    QTest.keyClick(plot.analog, Qt.Key_Right, Qt.ControlModifier)
    first = round(sample())
    assert sample() == pytest.approx(first, abs=1e-3) and 0 < first - began <= 1
    for _ in range(5):
        QTest.keyClick(plot.analog, Qt.Key_Right, Qt.ControlModifier)
    assert sample() == pytest.approx(first + 5, abs=1e-3), "none missed and none stuck on"
    QTest.keyClick(plot.analog, Qt.Key_Left, Qt.ControlModifier)
    assert sample() == pytest.approx(first + 4, abs=1e-3)
    plot.set_cursor(0, (record.total - 1) / record.rate - origin)
    last = plot.cursor_time(0)
    QTest.keyClick(plot.analog, Qt.Key_Right, Qt.ControlModifier)
    assert plot.cursor_time(0) == last, "nothing further that way"


def test_the_cursor_the_keys_move_is_drawn_the_thicker_and_dragging_picks_it(plot):
    def widths():
        return [lines[0].pen.width() for lines in plot._cursor_lines]

    assert plot.picked_cursor == 0 and widths() == [2, 1]
    plot._cursor_lines[1][0].sigDragged.emit(plot._cursor_lines[1][0])
    assert plot.picked_cursor == 1 and widths() == [1, 2]
    plot.cursors.setCurrentIndex(1)
    assert plot.picked_cursor == 0 and widths() == [1, 1], "with one there is none to tell it from"
    QTest.keyClick(plot.analog, Qt.Key_2)
    assert plot.picked_cursor == 0


@pytest.mark.parametrize("scale", [1, 2])
def test_the_time_under_the_plots_is_wholly_in_view(app, scale):
    """Over the border that shows the focus, it was cut off."""
    from pyscopegui.ui.main_window import MainWindow

    original = QFont(app.font())
    larger = QFont(original)
    larger.setPointSizeF(original.pointSizeF() * scale)
    app.setFont(larger)
    try:
        window = shown(app, MainWindow())
        bottom = window.scope.digital
        label = bottom.getAxis("bottom").label
        inside = label.boundingRect().adjusted(4, 4, -4, -4)  # less the document's margin
        place = bottom.mapFromScene(label.mapRectToScene(inside)).boundingRect()
        assert bottom.viewport().rect().contains(place)
        window.close()
        window.deleteLater()
    finally:
        app.setFont(original)


def test_the_plots_bar_goes_on_to_another_line_and_cuts_nothing(app, plot):
    """At a large text size its last buttons lost their words."""
    bar = plot.time.parentWidget()
    controls = [w for w in bar.children() if isinstance(w, QWidget) and not w.isHidden()]
    for width in (bar.sizeHint().width(), bar.sizeHint().width() // 2):
        bar.resize(width, bar.height())
        app.processEvents()
        places = [control.geometry() for control in controls]
        assert all(0 <= place.left() and place.right() <= width for place in places)
        assert all(w.width() >= w.minimumSizeHint().width() for w in controls)
        assert not any(a.intersects(b) for a, b in itertools.combinations(places, 2))
    assert len({place.center().y() // 10 for place in places}) > 1, "on more lines than one"


def test_a_setting_waiting_to_be_applied_is_marked_by_more_than_colour():
    from pyscopegui.ui.instrument_view import MARKED, PENDING

    for style in (MARKED, PENDING):
        assert "bold" in style and "italic" in style


def test_with_no_cursor_the_keys_move_nothing(plot):
    plot.cursors.setCurrentIndex(0)
    before = plot.cursor_time(0)
    QTest.keyClick(plot.analog, Qt.Key_Right)
    assert plot.cursor_time(0) == before
