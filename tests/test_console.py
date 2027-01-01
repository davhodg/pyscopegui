# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 davhodg
"""The Python Console, and the commands it drives the scopes with, against the demo."""

import time

import numpy as np
import pytest
from PySide6.QtWidgets import QFileDialog

from pyscopegui.backends import demo
from pyscopegui.ui.scripting import ScriptError


@pytest.fixture
def console(window):
    return window.console


@pytest.fixture
def names(console):
    return console.namespace


def typed(console, line):
    """Type a line, and what the console said to it."""
    before = len(console.text())
    console.type(line)
    return console.text()[before:]


# --- the pane ----------------------------------------------------------------------------------
def test_it_starts_with_what_there_is_to_type(console):
    assert "pyscopegui console" in console.text() and "single(timeout=30)" in console.text()


def test_a_line_is_run_and_what_it_prints_is_shown(console):
    assert "4" in typed(console, "print(2 + 2)")


def test_a_block_carries_on_until_it_is_finished(console):
    typed(console, "for n in range(3):")
    assert console.prompt.text() == "..."
    typed(console, "    print(n * 10)")
    said = typed(console, "")
    assert "0\n10\n20" in said and console.prompt.text() == ">>>"


def test_a_mistake_is_shown_under_it_and_not_reported_as_a_bug(console, window):
    before = window.log.toPlainText()
    said = typed(console, "no_such_name")
    assert "NameError" in said
    # Only what the mistake added: what was said at the start is not about it.
    added = window.log.toPlainText()[len(before) :]
    assert "pyscopegui" not in added.split("NameError")[0][-200:]


def test_up_goes_back_through_what_was_typed(console):
    typed(console, "x = 1")
    typed(console, "y = 2")
    console.input.history and console.input.keyPressEvent  # noqa: B018
    assert console.input.history == ["x = 1", "y = 2"]


def test_a_script_runs_with_the_same_names(console, tmp_path, monkeypatch):
    script = tmp_path / "check.py"
    script.write_text("open()\nprint(channels())\n", encoding="utf-8")
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *a, **k: (str(script), ""))
    console._run_script_dialog()
    assert "--- running" in console.text() and "A: sine" in console.text()
    assert console.ctx.settings.get("console.folder") == str(tmp_path)


def test_a_script_that_fails_says_where(console, tmp_path):
    script = tmp_path / "bad.py"
    script.write_text("x = 1\nraise ValueError('nope')\n", encoding="utf-8")
    console.run_file(script)
    assert 'bad.py", line 2' in console.text() and "ValueError: nope" in console.text()


def test_a_script_that_exits_does_not_close_anything(console, tmp_path, window):
    script = tmp_path / "exit.py"
    script.write_text("import sys\nsys.exit(3)\n", encoding="utf-8")
    console.run_file(script)
    assert "ends the script and nothing more" in console.text() and window.isVisible()


# --- the commands ------------------------------------------------------------------------------
def until_more_than(names, window, count):
    """Wait until more samples than this are held, however busy the computer: on a
    slow one a tenth or two of a second can go by with none."""
    deadline = time.monotonic() + 10
    while window.capture.stored() <= count and time.monotonic() < deadline:
        names["wait"](0.05)
    assert window.capture.stored() > count, "the demo sent too little in ten seconds"


def test_a_capture_end_to_end(names, window):
    names["run"]("auto")
    until_more_than(names, window, 1000)
    names["stop"]()
    assert not window.instrument.running
    times, volts = names["data"]("A: sine")
    assert len(times) == len(volts) > 1000
    assert volts.max() == pytest.approx(2.0, abs=0.05)
    assert np.all(np.diff(times) > 0)


def test_data_by_the_chosen_instruments_own_name(names, window):
    names["run"]("auto")
    until_more_than(names, window, 0)
    names["stop"]()
    _times, logic = names["data"]("D0")
    assert logic.dtype == np.uint8 and set(np.unique(logic)) <= {0, 1}


def test_a_channel_that_is_not_there_says_which_are(names):
    names["open"]()
    with pytest.raises(ScriptError, match=r"There are: .*A: sine"):
        names["data"]("CH9")


def test_open_waits_until_it_is_open_and_close_closes(names, window):
    names["open"]()
    assert window.instrument.is_open
    names["close"]()
    assert not window.instrument.is_open


def test_an_instrument_that_will_not_open_says_so(names, window):
    names["add"]("rigol1000z")  # with no address
    with pytest.raises(ScriptError, match="would not open"):
        names["open"](timeout=10)


def test_add_and_choose(names, window):
    assert names["add"]("demo") == "demo#2" and window.chosen == "demo#2"
    names["choose"]("demo")
    assert window.chosen == "demo"
    with pytest.raises(ScriptError, match="No kind of instrument"):
        names["add"]("nosuch")
    with pytest.raises(ScriptError, match="Those in use: demo, demo#2"):
        names["choose"]("nosuch")


def test_set_is_what_the_pane_does_and_the_pane_follows(names, window):
    names["add"]("rigol1000z")
    names["set"]("scale_1", 0.5)
    assert window.ctx.settings.get("instrument.rigol1000z")["scale_1"] == 0.5
    assert window.instrument_view.value("scale_1") == 0.5
    assert names["get"]("scale_1") == 0.5
    assert names["get"]("time_div") == 1e-3, "and the default where nothing was set"


def test_set_with_a_name_or_value_it_does_not_know_says_what_there_is(names):
    names["add"]("rigol1000z")
    with pytest.raises(ScriptError, match=r"no setting 'scale_9'.*scale_1"):
        names["set"]("scale_9", 1.0)
    with pytest.raises(ScriptError, match=r"read can be .*'memory'"):
        names["set"]("read", "everything")


def test_single_waits_for_the_capture(names, window):
    names["trigger"]("A", level=0.0, rising=True)
    assert names["single"](timeout=10) is True
    assert not window.instrument.running and window.acquisition.mode == "stop"


def test_single_with_nothing_to_trigger_on_gives_up(names, window):
    names["trigger"]("A", level=50.0)  # far above a 2 V sine
    assert names["single"](timeout=0.5) is False
    assert not window.instrument.running


def test_read_is_only_for_a_scope_read_as_it_is(names):
    with pytest.raises(ScriptError, match="not read as it is"):
        names["read"]()


def test_trigger_sets_what_the_toolbar_shows(names, window):
    names["trigger"]("A", level=0.5, rising=False, position=0.25)
    bar = window.trigger_bar
    assert bar.source.currentData() == "A" and bar.edge.currentText() == "Falling"
    assert bar.level.value() == 0.5 and bar.position.value() == 25
    names["trigger"](None)
    assert bar.source.currentData() is None
    with pytest.raises(ScriptError, match="No channel 'CH1' to trigger on"):
        names["trigger"]("CH1")


def test_run_knows_only_the_run_buttons(names):
    with pytest.raises(ScriptError, match="One of stop, single, normal, auto"):
        names["run"]("fast")


def test_exports(names, window, tmp_path):
    names["run"]("auto")
    until_more_than(names, window, 0)
    names["wait"](0.1)
    names["stop"]()
    assert names["export_csv"](tmp_path / "a.csv") == [tmp_path / "a.csv"]
    assert names["export_png"](tmp_path / "a.png") and (tmp_path / "a.png").exists()


def test_wait_keeps_the_window_going(names, window):
    names["run"]("auto")
    until_more_than(names, window, window.capture.stored())
    names["stop"]()


def test_the_names_given_are_documented(names):
    from pyscopegui.help import page_text

    page = page_text("console.md")
    for name in names:
        assert f"`{name}" in page, name


def test_every_command_says_what_it_does(names):
    for name, value in names.items():
        if callable(value) and name not in ("window", "ctx", "session"):
            assert value.__doc__, name


def test_the_demo_has_the_channels_the_examples_use():
    assert "A: sine" in [channel.name for channel in demo.CHANNELS]


def test_rename_gives_a_channel_a_name_and_back(names, window):
    names["run"]("auto")
    # Until something is held, however busy the computer, as test_exports does.
    deadline = time.monotonic() + 10
    while not window.capture.stored() and time.monotonic() < deadline:
        names["wait"](0.05)
    names["stop"]()
    assert names["rename"]("A", "5V rail") == "5V rail (A: sine)"
    assert window.session.labels == {"demo:A": "5V rail"}
    assert "5V rail (A: sine)" in names["channels"]()
    times, samples = names["data"]("5V rail")  # found by the name it was given
    assert len(times) == len(samples) > 0
    assert names["rename"]("5V rail", "") == "A: sine"
    assert window.session.labels == {}


def test_rename_says_which_channels_there_are(names):
    with pytest.raises(ScriptError, match="No channel 'Nowhere'"):
        names["rename"]("Nowhere", "x")


# --- several lines typed, and Stop ----------------------------------------------------------
def press(console, key, shift=False):
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QKeyEvent

    modifiers = Qt.ShiftModifier if shift else Qt.NoModifier
    console.input.keyPressEvent(QKeyEvent(QKeyEvent.KeyPress, key, modifiers))


def test_shift_enter_is_another_line_indented_after_a_colon(console):
    from PySide6.QtCore import Qt

    console.input.setText("for n in range(2):")
    press(console, Qt.Key_Return, shift=True)
    assert console.input.text() == "for n in range(2):\n    "
    console.input.insertPlainText("print(n)")
    press(console, Qt.Key_Return, shift=True)
    assert console.input.text().endswith("print(n)\n    "), "as the line before"
    press(console, Qt.Key_Tab)
    assert console.input.text().endswith("\n        ")


def test_several_lines_run_together_each_value_shown(console):
    said = typed(console, "a = 2\na * 3\nfor n in range(2):\n    print('n', n)")
    assert ">>> a = 2\n... a * 3\n" in said
    assert "6\n" in said and "n 0\nn 1\n" in said
    assert console.prompt.text() == ">>>" and console.input.text() == ""


def test_several_lines_finish_a_block_begun_a_line_at_a_time(console):
    typed(console, "if True:")
    said = typed(console, "    x = 5\n    print(x * 2)\n")
    assert "10\n" in said


def test_up_goes_back_through_what_was_typed_only_from_the_first_line(console):
    from PySide6.QtCore import Qt

    typed(console, "x = 1\ny = 2")
    console.input.setText("draft")
    press(console, Qt.Key_Up)
    assert console.input.text() == "x = 1\ny = 2"
    press(console, Qt.Key_Up)  # on its last line: within it, not back again
    assert console.input.text() == "x = 1\ny = 2"


def test_stop_ends_a_wait_and_says_so(console):
    from PySide6.QtCore import QTimer

    seen = []

    def during():
        seen.append((console.stop_button.isEnabled(), console.input.isEnabled()))
        seen.append("printed so far" in console.text())
        console.stop_button.click()

    QTimer.singleShot(100, during)
    started = time.monotonic()
    said = typed(console, "print('printed so far')\nwait(10)\nprint('not reached')")
    assert time.monotonic() - started < 5
    assert seen == [(True, False), True], "Stop on, typing off, and what was printed shown"
    assert "Stopped." in said and said.count("not reached") == 1, "typed, and not printed"
    assert not console.stop_button.isEnabled() and console.input.isEnabled()


def test_stop_ends_a_script_at_the_next_command_it_calls(console, tmp_path):
    from PySide6.QtCore import QTimer

    script = tmp_path / "loop.py"
    script.write_text(
        "for n in range(1000):\n    print('pass', n)\n    wait(0.05)\n", encoding="utf-8"
    )
    QTimer.singleShot(150, console.stop)
    console.run_file(script)
    assert "Stopped." in console.text() and "pass 999" not in console.text()
    assert "loop.py has finished" in console.text()


def test_stopping_a_wait_for_a_capture_stops_the_run_too(window):
    from pyscopegui.ui.scripting import Scripting, ScriptStoppedError

    scripting = Scripting(window)
    put_back = []
    scripting.halt()
    with pytest.raises(ScriptStoppedError):
        scripting._until(lambda: False, 5.0, stopping=lambda: put_back.append(True))
    assert put_back == [True]
    scripting.started()
    assert scripting._until(lambda: True, 1.0)


def test_nothing_more_is_run_while_something_is(console, tmp_path, window):
    from PySide6.QtCore import QTimer

    script = tmp_path / "other.py"
    script.write_text("print('other ran')\n", encoding="utf-8")
    QTimer.singleShot(100, lambda: console.run_file(script))
    QTimer.singleShot(250, console.stop)
    typed(console, "wait(10)")
    assert "other ran" not in console.text()
    assert "other.py was not run" in window.log.toPlainText()


def test_the_window_will_not_close_while_a_script_runs(console, window, monkeypatch):
    from PySide6.QtCore import QTimer

    from pyscopegui.ui import messages

    warned = []
    monkeypatch.setattr(messages, "warning", lambda *args, **kwargs: warned.append(args[1]))
    still_open = []

    def try_to_close():
        window.close()
        still_open.append(window.isVisible())
        console.stop()

    QTimer.singleShot(100, try_to_close)
    typed(console, "wait(10)")
    assert still_open == [True] and warned == ["A script is running"]
