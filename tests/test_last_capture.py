# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 davhodg
"""What is on the plot on closing is kept in the workspace, and opened again next time."""

import json
import time

import pytest
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication

from pyscopegui.core import last_capture
from pyscopegui.ui.progress import CancelledError


def ran(window, seconds=0.2):
    """The demo run, with a fifth of a second of it held, and stopped."""
    # This window looks for a last capture once it is up, as any does. Before it
    # keeps one of its own: left waiting, it can look after that instead, and
    # take what the next window is to find.
    QApplication.processEvents()
    window.set_mode("auto")
    window.instrument._started -= seconds
    window.instrument._tick()
    window.set_mode("stop")
    window.scope.redraw()
    return window


def another(app):
    from pyscopegui.ui.main_window import MainWindow

    made = MainWindow()
    made.show()
    # Opened again once the window is up, by a timer of its own: one set after it
    # has run only when it has, which on a slow computer is not the first time round.
    up = []
    QTimer.singleShot(0, lambda: up.append(True))
    deadline = time.monotonic() + 5
    while not up and time.monotonic() < deadline:
        app.processEvents()
    app.processEvents()  # and the file's samples arrive from the event loop
    return made


def where(window):
    return last_capture.folder(window.ctx.workspace_dir)


# --- the folder --------------------------------------------------------------------------------
def test_what_is_kept_takes_the_place_of_what_was(tmp_path):
    folder = tmp_path / last_capture.FOLDER
    folder.mkdir()
    (folder / "old.pyscp").write_bytes(b"old")

    def write(into):
        (into / "new.pyscp").write_bytes(b"new")
        return [into / "new.pyscp"]

    assert last_capture.replace(folder, write, ["cut"]) == [folder / "new.pyscp"]
    assert last_capture.kept(folder) == ([folder / "new.pyscp"], ["cut"])
    assert not folder.with_name(folder.name + ".new").exists()


@pytest.mark.parametrize("problem", [CancelledError, OSError])
def test_a_keep_that_fails_part_way_leaves_the_last_one(tmp_path, problem):
    folder = tmp_path / last_capture.FOLDER
    folder.mkdir()
    (folder / "old.pyscp").write_bytes(b"old")

    def write(into):
        (into / "half.pyscp").write_bytes(b"ha")
        raise problem

    with pytest.raises(problem):
        last_capture.replace(folder, write, [])
    assert last_capture.kept(folder) == ([folder / "old.pyscp"], [])
    assert not folder.with_name(folder.name + ".new").exists()


def test_what_was_cut_is_kept_even_with_nothing_to_open(tmp_path):
    """So that the one before is not opened instead of one too long to keep."""
    folder = tmp_path / last_capture.FOLDER
    folder.mkdir()
    (folder / "old.pyscp").write_bytes(b"old")
    last_capture.replace(folder, lambda _into: [], ["not kept"])
    assert last_capture.kept(folder) == ([], ["not kept"])


def test_a_note_that_cannot_be_read_is_nothing_said(tmp_path):
    folder = tmp_path / last_capture.FOLDER
    folder.mkdir()
    (folder / last_capture.NOTE).write_text("[nonsense", encoding="utf-8")
    assert last_capture.kept(folder) == ([], [])
    (folder / last_capture.NOTE).write_text(json.dumps({"cut": [1, "said"]}), encoding="utf-8")
    assert last_capture.kept(folder) == ([], ["said"])
    assert last_capture.kept(tmp_path / "none") == ([], [])


@pytest.mark.parametrize(
    ("count", "each", "limit", "least", "left_out"),
    [
        (1000, 2.0, 1000, 0, 500),  # the newest 500 come to the limit
        (1000, 2.125, 1000, 0, 530),  # rounded so as to be under it, not over
        (1000, 2.0, 1000, 800, 200),  # never less than the plot shows
        (100, 2.0, 1000, 800, 0),  # and never more than there is
        (1000, 0.0, 1000, 0, 0),  # nothing to it at all
        (0, 2.0, 1000, 0, 0),
    ],
)
def test_the_newest_part_that_fits(count, each, limit, least, left_out):
    assert last_capture.newest_fitting(count, each, limit, least) == left_out


def test_a_choice_saved_wrong_is_the_default():
    assert last_capture.chosen("nonsense") == last_capture.NEWEST
    assert last_capture.chosen(last_capture.OFF) == last_capture.OFF


# --- in the window -----------------------------------------------------------------------------
def test_what_was_on_the_plot_is_open_again_next_time(window, app):
    before = ran(window).session.units["demo"].capture.records["A"].view().copy()
    window.close()
    files, cut = last_capture.kept(where(window))
    assert [path.name for path in files] == ["demo.pyscp"] and cut == []
    again = another(app)
    try:
        assert "file" in again.added and again.chosen == "demo", "the one chosen stays chosen"
        unit = again.session.units["file"]
        assert (unit.capture.records["A"].view() == before).all()
        assert "last closed is open again, as a capture" in again.log.toPlainText()
    finally:
        again.close()
        again.deleteLater()


def test_looking_at_it_and_closing_keeps_it_and_leaves_no_tab_behind(window, app):
    ran(window).close()
    again = another(app)
    again.close()
    again.deleteLater()
    assert "file" not in again.ctx.settings.get("instruments.added", again.added)
    assert [path.name for path in last_capture.kept(where(again))[0]] == ["demo.pyscp"]
    third = another(app)
    try:
        assert third.added.count("file") == 1, "opened once, from the folder"
    finally:
        third.close()
        third.deleteLater()


def test_a_tab_left_by_a_pyscopegui_that_did_not_close_is_opened_afresh(window, app):
    ran(window).close()
    again = another(app)
    # As if it had not closed: the tab is saved in the pane, and the folder is there.
    again._save_instruments()
    saved = list(again.added)
    again.deleteLater()
    from pyscopegui.ui.main_window import MainWindow

    third = MainWindow()
    assert third.added == saved
    third.show()
    app.processEvents()
    app.processEvents()
    try:
        assert third.added.count("file") == 1
    finally:
        third.close()
        third.deleteLater()


def test_not_kept_when_so_chosen(window, app):
    window.ctx.settings.set(last_capture.KEY, last_capture.OFF)
    ran(window).close()
    assert last_capture.kept(where(window)) == ([], [])


def test_one_too_long_is_not_kept_when_so_chosen_and_that_is_said_once(window, app, monkeypatch):
    monkeypatch.setattr(last_capture, "LIMIT", 100)
    window.ctx.settings.set(last_capture.KEY, last_capture.SMALL)
    ran(window).close()
    assert last_capture.kept(where(window))[0] == []
    again = another(app)
    try:
        assert "file" not in again.added
        assert "Demo signals was not kept: it held " in again.log.toPlainText()
        assert not where(again).exists(), "said once"
    finally:
        again.close()
        again.deleteLater()


def test_asked_about_one_too_long_and_not_kept(window, app, monkeypatch):
    monkeypatch.setattr(last_capture, "LIMIT", 100)
    window.ctx.settings.set(last_capture.KEY, last_capture.ASK)
    asked = []
    monkeypatch.setattr(window, "_ask_about_long", lambda *said: asked.append(said) or "off")
    ran(window).close()
    assert len(asked) == 1 and asked[0][0] == "Demo signals"
    assert last_capture.kept(where(window))[0] == []


def test_asked_about_one_too_long_and_kept_whole(window, app, monkeypatch):
    monkeypatch.setattr(last_capture, "LIMIT", 100)
    window.ctx.settings.set(last_capture.KEY, last_capture.ASK)
    monkeypatch.setattr(window, "_ask_about_long", lambda *_said: "all")
    held = len(ran(window).session.units["demo"].capture.records["A"].view())
    window.close()
    from pyscopegui.core import capture_file

    files, cut = last_capture.kept(where(window))
    assert cut == [] and len(capture_file.load(files[0])) == held


def test_one_too_long_is_cut_to_its_newest_part_and_that_is_said(window, app, monkeypatch):
    from pyscopegui.core import capture_file
    from pyscopegui.ui.scope_view import _bytes_each

    unit = ran(window).session.units["demo"]
    records = [r for r in unit.capture.records.values() if r.count]
    window.scope.window_s.setValue(window.scope.window_s.minimum())
    shown = round(window._longest_window() * records[0].rate)
    held = len(records[0].view())
    newest = records[0].view()[-shown:].copy()
    assert 50 < shown < held
    # Room for 50 samples: what the plot shows is kept, all the same.
    monkeypatch.setattr(last_capture, "LIMIT", 50 * _bytes_each(records))
    window.close()
    files, cut = last_capture.kept(where(window))
    loaded = capture_file.load(files[0])
    assert len(loaded) == shown and (loaded.data["A"] == newest).all()
    assert len(cut) == 1 and cut[0].startswith("Demo signals: kept the last ")


def test_the_choice_is_in_tools_settings(window):
    actions = window.last_capture_menu.actions()
    assert [a.isChecked() for a in actions] == [True, False, False, False]
    actions[3].trigger()
    assert window.ctx.settings.get(last_capture.KEY) == last_capture.OFF
