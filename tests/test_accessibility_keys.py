# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 davhodg
"""Tooltips from the keyboard, what a screen reader is told, traces told apart by
shape, and the plot zoomed and moved without a mouse."""

import gc
import weakref

import numpy as np
import pytest
from PySide6.QtCore import QSettings, Qt
from PySide6.QtGui import QShortcut
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QDialog,
    QLineEdit,
    QMenu,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QToolTip,
    QVBoxLayout,
    QWidget,
)

from pyscopegui.ui import announce, explain, plot_marks
from pyscopegui.ui.scope_view import MANUAL, NAME, Y1, Y2
from tests.test_accessibility import plot  # noqa: F401


@pytest.fixture(autouse=True)
def clean():
    QSettings().remove(plot_marks.SETTING)
    yield
    QSettings().remove(plot_marks.SETTING)
    QToolTip.hideText()


# --- tooltips --------------------------------------------------------------------------------
def test_what_is_explained_is_the_part_picked_out_then_the_control_then_what_holds_it(app):
    outer = QWidget()
    outer.setToolTip("outer")
    box = QLineEdit(outer)
    assert explain.explanation(box)[0] == "outer"
    box.setToolTip("box")
    assert explain.explanation(box)[0] == "box"

    table = QTableWidget(1, 2, outer)
    table.setToolTip("table")
    cell = QTableWidgetItem("x")
    cell.setToolTip("cell")
    table.setItem(0, 0, cell)
    table.setCurrentCell(0, 0)
    assert explain.explanation(table)[0] == "cell"
    table.setCurrentCell(0, 1)
    assert explain.explanation(table)[0] == "table"

    choice = QComboBox(outer)
    choice.setToolTip("drop-down")
    choice.addItem("one")
    choice.setItemData(0, "the first", Qt.ToolTipRole)
    said = explain.explanation(choice)[0]
    assert "drop-down" in said and "the first" in said


def test_a_window_is_where_looking_for_an_explanation_stops(app):
    outer = QWidget()
    outer.setToolTip("outer")
    dialog = QDialog(outer)
    button = QPushButton("OK", dialog)
    assert explain.explanation(button)[0] == ""


def test_a_dialog_has_the_keys_once_it_has_the_focus(app):
    explain.follow(app)
    dialog = QDialog()
    box = QLineEdit(dialog)
    box.setToolTip("what it is for")
    dialog.show()
    dialog.activateWindow()
    box.setFocus()
    app.processEvents()
    assert QApplication.focusWidget() is box
    # The shortcut rather than the keys: on macOS's off-screen platform the
    # dialog is never the active window, and Qt gives a window's keys to that.
    (keys,) = [
        shortcut
        for shortcut in dialog.findChildren(QShortcut)
        if shortcut.key().toString() == explain.KEYS
    ]
    keys.activated.emit()
    assert QToolTip.isVisible() and QToolTip.text() == "what it is for"
    kept = len(dialog.findChildren(QShortcut))
    keys.activated.emit()
    app.processEvents()
    assert len(dialog.findChildren(QShortcut)) == kept, "one to a window, however often it is used"
    dialog.close()


def test_an_open_menu_explains_the_entry_picked_out(app):
    menu = QMenu()
    explain.in_menu(menu)
    entry = menu.addAction("Read")
    entry.setToolTip("Reads it.")
    plain = menu.addAction("Plain")
    menu.popup(menu.pos())
    menu.setActiveAction(plain)
    QTest.keyClick(menu, Qt.Key_F1, Qt.ControlModifier)
    assert not QToolTip.isVisible()
    menu.setActiveAction(entry)
    QTest.keyClick(menu, Qt.Key_F1, Qt.ControlModifier)
    assert QToolTip.text() == "Reads it." and menu.isVisible()
    menu.close()


@pytest.mark.parametrize(
    ("key", "modifier", "opened"),
    [
        (Qt.Key_Down, Qt.AltModifier, True),
        (Qt.Key_Up, Qt.AltModifier, True),
        (Qt.Key_F4, Qt.NoModifier, True),
        (Qt.Key_F4, Qt.AltModifier, False),
        (Qt.Key_Down, Qt.NoModifier, False),
    ],
)
def test_the_keys_open_what_is_under_a_buttons_arrow(plot, monkeypatch, key, modifier, opened):  # noqa: F811
    button = plot.export_button
    pressed, shown = [], []
    monkeypatch.setattr(button, "showMenu", lambda: shown.append(1))
    button.clicked.disconnect()  # not a file dialog
    button.clicked.connect(lambda: pressed.append(1))
    QTest.keyClick(button, key, modifier)
    assert shown == ([1] if opened else []) and not pressed
    QTest.keyClick(button, Qt.Key_Space)
    assert pressed == [1], "and Space still presses it"


def test_add_instrument_has_the_keys_too(window, monkeypatch):
    shown = []
    monkeypatch.setattr(window.instrument_bar.add, "showMenu", lambda: shown.append(1))
    QTest.keyClick(window.instrument_bar.add, Qt.Key_F4)
    assert shown == [1]


# --- what is greyed ----------------------------------------------------------------------------
def test_the_greyed_controls_nearest_the_focus_are_explained(app):
    window = QWidget()
    outer = QVBoxLayout(window)
    near, far = QWidget(), QWidget()
    outer.addWidget(near)
    outer.addWidget(far)
    row = QVBoxLayout(near)
    box, waiting, hidden = QLineEdit(), QPushButton("&Send"), QPushButton("Gone")
    for widget in (box, waiting, hidden):
        row.addWidget(widget)
    waiting.setEnabled(False)
    waiting.setToolTip("needs a scope")
    hidden.setEnabled(False)
    hidden.setToolTip("never shown")
    hidden.hide()
    other = QPushButton("Far", far)
    other.setEnabled(False)
    other.setToolTip("elsewhere")
    said, _where = explain.greyed(box)
    assert "Send" in said and "needs a scope" in said
    assert "never shown" not in said and "elsewhere" not in said
    waiting.setEnabled(True)
    assert "elsewhere" in explain.greyed(box)[0], "then whatever is further off"
    other.setEnabled(True)
    assert explain.greyed(box)[0] == explain.NOTHING_GREYED


# --- said aloud --------------------------------------------------------------------------------
@pytest.fixture
def heard(app, monkeypatch):
    window = QWidget()
    announcer = announce.Announcer(window)
    said = []
    monkeypatch.setattr(announce.Announcer, "is_heard", staticmethod(lambda: True))
    monkeypatch.setattr(announcer, "_announce", lambda text, urgent: said.append((text, urgent)))
    yield announcer, said
    window.deleteLater()


def test_what_comes_close_together_is_said_together_and_not_all_of_it(heard):
    announcer, said = heard
    for i in range(10):
        announcer.say(f"failure {i}", urgent=i == 4)
        announcer.say(f"failure {i}")
    announcer._gather.timeout.emit()
    ((text, urgent),) = said
    assert "failure 0" in text and "failure 9" not in text
    assert text.count("failure 0") == 1 and urgent
    assert str(10 - announce.AT_MOST) in text
    announcer.say("one more")
    announcer._gather.timeout.emit()
    assert said[-1] == ("one more", False), "and the next starts afresh"


def test_only_the_first_line_is_said_and_not_at_any_length():
    assert announce.first_line("\n one \ntwo") == "one"
    assert len(announce.first_line("x" * 10_000)) < 300


def test_nothing_is_gathered_with_no_screen_reader(app, monkeypatch):
    monkeypatch.setattr(announce.Announcer, "is_heard", staticmethod(lambda: False))
    window = QWidget()
    announcer = announce.Announcer(window)
    announcer.say("unheard")
    assert not announcer._waiting and not announcer._gather.isActive()


def test_an_announcement_is_taken_by_qt(app):
    window = QWidget()
    for urgent in (False, True):
        announce.Announcer(window)._announce("said", urgent)


def test_problems_good_news_and_the_end_of_a_run_are_said_and_chatter_is_not(window, monkeypatch):
    said = []
    monkeypatch.setattr(
        window.announcer, "say", lambda text, urgent=False: said.append((text, urgent))
    )
    window.events.information("chatter")
    assert not said
    window.events.warning("odd")
    window.events.error("broken")
    window.events.good("right again")
    assert said == [("odd", False), ("broken", True), ("right again", False)]
    said.clear()
    window.set_mode("auto")
    assert not said, "they started it themselves"
    window.set_mode("stop")
    assert len([text for text, _urgent in said if text.endswith("stopped.")]) == 1


def test_the_help_menu_says_which_keys_explain(window):
    texts = [action.text() for action in window.help_menu.menu.actions()]
    assert any(explain.KEYS in text for text in texts)
    assert any(explain.GREYED_KEYS in text for text in texts)


# --- shapes on the traces ---------------------------------------------------------------------
def test_shapes_are_put_on_every_analog_trace_and_taken_off_again(window, plot):  # noqa: F811
    def icon(key):
        return plot.channel_list._items[key].icon(NAME)

    assert not plot._marks and icon("demo:A").isNull()
    window.marks_action.setChecked(True)
    plot.redraw()
    assert set(plot._marks) == {"demo:A", "demo:B"}, "a logic channel has its name by its lane"
    assert len({plot_marks.shape(marks.index) for marks in plot._marks.values()}) == 2
    (low, high), _y = plot.analog.getViewBox().viewRange()
    for key, marks in plot._marks.items():
        at, values = marks.getData()
        curve = plot._curves[key]
        assert len(at) and low <= at.min() and at.max() <= high
        assert np.allclose(values, np.interp(at, curve.xData, curve.yData))
        assert not icon(key).isNull()
    assert icon("demo:D0").isNull()
    window.marks_action.setChecked(False)
    assert not plot._marks and icon("demo:A").isNull()


def test_there_is_no_shape_in_a_gap(app):
    import pyqtgraph as pg

    curve = pg.PlotDataItem([0.0, 1.0, 2.0, 3.0], [1.0, np.nan, np.nan, 1.0])
    marks = plot_marks.Marks(curve, 0)
    marks.show_on(0.0, 3.0, "#000000")
    assert np.isfinite(marks.getData()[1]).all()


@pytest.mark.parametrize("curve_first", [True, False])
def test_a_curve_and_its_shapes_can_be_let_go_of_in_either_order(app, curve_first):
    """Freed twice over is a crash, which takes the whole run with it."""
    import pyqtgraph as pg

    for _ in range(20):
        held = [pg.PlotDataItem([0.0, 1.0], [1.0, 1.0])]
        gone = weakref.ref(held[0])
        held.append(plot_marks.Marks(held[0], 0))
        held[1].show_on(0.0, 1.0, "#000000")
        del held[0 if curve_first else 1]
        held.clear()
        gc.collect()
        assert gone() is None


def test_shapes_stay_at_the_same_times_as_the_plot_scrolls():
    before, after = plot_marks.places(0.0, 10.0, 1), plot_marks.places(3.0, 13.0, 1)
    assert set(before[before >= 3.0]) <= set(after)


# --- zooming and moving -----------------------------------------------------------------------
def span(plot, way=0, axis=Y1):  # noqa: F811
    low, high = plot._y_boxes[axis].viewRange()[way]
    return low, high - low


def test_time_is_zoomed_and_moved_from_the_keyboard(plot):  # noqa: F811
    for which in (plot.analog, plot.digital):
        plot.time.setCurrentText("Follow")
        plot.analog.setXRange(0.0, 0.1, padding=0)
        QTest.keyClick(which, Qt.Key_Plus, Qt.ShiftModifier)
        assert plot.time.currentText() == MANUAL
        low, wide = span(plot)
        assert wide == pytest.approx(0.08) and low == pytest.approx(0.01), "about the middle"
        QTest.keyClick(which, Qt.Key_Minus)
        assert span(plot) == pytest.approx((0.0, 0.1))
        cursors = plot.cursor_time(0), plot.cursor_time(1)
        QTest.keyClick(which, Qt.Key_Right, Qt.AltModifier)
        assert span(plot) == pytest.approx((0.01, 0.1))
        assert (plot.cursor_time(0), plot.cursor_time(1)) == cursors
        QTest.keyClick(which, Qt.Key_Left, Qt.AltModifier)
        plot.redraw()
        assert span(plot) == pytest.approx((0.0, 0.1)), "and it stays there"


@pytest.mark.parametrize(("axis", "held"), [(Y1, Qt.NoModifier), (Y2, Qt.ShiftModifier)])
def test_each_voltage_axis_is_zoomed_and_moved_from_the_keyboard(plot, axis, held):  # noqa: F811
    other = Y2 if axis == Y1 else Y1
    plot._y_boxes[axis].setYRange(-1.0, 1.0, padding=0)
    still = span(plot, 1, other)
    QTest.keyClick(plot.analog, Qt.Key_Up, held | Qt.ControlModifier)
    assert span(plot, 1, axis) == pytest.approx((-0.8, 1.6))
    assert plot.y_mode.currentText() == MANUAL
    QTest.keyClick(plot.analog, Qt.Key_Down, held | Qt.ControlModifier)
    QTest.keyClick(plot.analog, Qt.Key_Up, held)
    plot.redraw()
    assert span(plot, 1, axis) == pytest.approx((-0.8, 2.0))
    assert span(plot, 1, other) == pytest.approx(still)


def test_the_logic_lanes_stay_where_they_are(plot):  # noqa: F811
    before = plot.digital.getViewBox().viewRange()[1]
    for held in (Qt.NoModifier, Qt.ControlModifier):
        QTest.keyClick(plot.digital, Qt.Key_Up, held)
    assert plot.digital.getViewBox().viewRange()[1] == before
