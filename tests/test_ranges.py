# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 davhodg
"""Whether each channel's range suits what it reads: over it, or too big for it."""

import numpy as np
import pytest

from pyscopegui.backends import picoscope2000
from pyscopegui.backends.base import LOST, Block, Channel, Scale, over_range
from pyscopegui.core.ranges import (
    CHANGED,
    FINER,
    OVER,
    STRETCH_S,
    WITHIN,
    WITHIN_S,
    Change,
    RangeWatch,
    lowest_and_highest,
)

FIVE = Channel("A", "A", full_scale=5.0, counts=True)
PER_COUNT = 5.0 / 32767


class Clock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now


def block(low_volts, high_volts, over=frozenset()):
    """A block of channel A going from one level to the other, as counts."""
    counts = np.array([low_volts, high_volts]) / PER_COUNT
    return Block(0, 1e6, {"A": counts.astype(np.int16)}, scales={"A": Scale(PER_COUNT)}, over=over)


def finer(_key):
    """A scope on its ±5 V range, which has ±2 V and ±1 V below it."""
    return [("500 mV/div", 2.0), ("200 mV/div", 1.0)]


def kinds(changes):
    return [change.kind for change in changes]


def watch_for(watch, clock, seconds, low, high, channel=FIVE):
    """Blocks of a signal from low to high for this long, a tenth of a second apart."""
    said = []
    for _ in range(round(seconds * 10)):
        clock.now += 0.1
        said += watch.examine(block(low, high), {"A": channel}, finer)
    return said


def test_over_is_said_once_when_it_starts_and_within_once_it_has_stayed_so():
    clock = Clock()
    watch = RangeWatch(clock)
    channels = {"A": FIVE}
    assert kinds(watch.examine(block(-6, 6, {"A"}), channels, finer)) == [OVER]
    clock.now = 0.5
    assert watch.examine(block(-6, 6, {"A"}), channels, finer) == [], "said once"
    assert watch.over() == {"A"}
    clock.now = 0.5 + WITHIN_S / 2
    assert watch.examine(block(-1, 1), channels, finer) == [], "not yet: it may go over again"
    clock.now = 0.5 + WITHIN_S
    assert kinds(watch.examine(block(-1, 1), channels, finer)) == [WITHIN]
    assert watch.over() == set()


def test_a_smaller_range_is_suggested_for_a_signal_that_would_fit_it():
    clock = Clock()
    watch = RangeWatch(clock)
    said = watch_for(watch, clock, 3 * STRETCH_S + 0.5, -1.0, 1.0)
    assert kinds(said) == [FINER]
    # ±1 V would hold it too, but not with room to spare.
    assert said[0].scale == "500 mV/div" and said[0].share == pytest.approx(0.2, abs=0.01)
    assert watch_for(watch, clock, 5, -1.0, 1.0) == [], "said once for the range"


def test_the_finest_scale_that_holds_it_is_named_so_that_one_change_does():
    clock = Clock()
    watch = RangeWatch(clock)
    said = watch_for(watch, clock, 3.5, -0.6, 0.6)
    assert [change.scale for change in said] == ["200 mV/div"]


def test_nothing_is_suggested_for_the_noise_of_an_input_with_nothing_on_it():
    clock = Clock()
    watch = RangeWatch(clock)
    # A few of an 8-bit scope's steps on ±5 V, which is 39 mV each.
    assert watch_for(watch, clock, 10, -0.08, 0.08) == []


def test_nothing_is_suggested_for_a_signal_that_is_only_there_now_and_then():
    clock = Clock()
    watch = RangeWatch(clock)
    said = watch_for(watch, clock, 1.05, -1.0, 1.0)
    said += watch_for(watch, clock, 1.0, -0.05, 0.05)  # a second of nothing
    said += watch_for(watch, clock, 1.0, -1.0, 1.0)
    assert said == []


def test_nothing_is_suggested_for_a_signal_too_big_for_the_next_range():
    clock = Clock()
    watch = RangeWatch(clock)
    # Within ±2 V, but not with room to spare.
    assert watch_for(watch, clock, 5, -1.9, 1.9) == []
    # Small, but off to one side: the ranges are either side of the middle.
    assert watch_for(watch, clock, 5, 1.7, 2.1) == []


def test_nothing_is_suggested_on_the_smallest_range():
    clock = Clock()
    watch = RangeWatch(clock)
    said = []
    for _ in range(40):
        clock.now += 0.1
        said += watch.examine(block(-1, 1), {"A": FIVE}, lambda _key: [])
    assert said == []


def test_a_new_range_starts_afresh_and_ends_what_was_suggested():
    clock = Clock()
    watch = RangeWatch(clock)
    assert kinds(watch_for(watch, clock, 3.5, -1.0, 1.0)) == [FINER]
    two = Channel("A", "A", full_scale=2.0, counts=True)
    said = watch_for(watch, clock, 0.1, -1.0, 1.0, two)
    assert kinds(said) == [CHANGED]


def test_a_new_range_ends_being_over_the_old_one():
    clock = Clock()
    watch = RangeWatch(clock)
    watch.examine(block(-6, 6, {"A"}), {"A": FIVE}, finer)
    ten = Channel("A", "A", full_scale=10.0, counts=True)
    assert kinds(watch.examine(block(-6, 6), {"A": ten}, finer)) == [WITHIN]


def test_nothing_is_suggested_while_it_is_over():
    clock = Clock()
    watch = RangeWatch(clock)
    said = []
    for _ in range(40):
        clock.now += 0.1
        said += watch.examine(block(-1, 1, {"A"}), {"A": FIVE}, finer)
    assert kinds(said) == [OVER]


def test_the_lowest_and_highest_come_from_counts_and_leave_out_lost_ones():
    counts = np.array([LOST, -100, 200], dtype=np.int16)
    lost = Block(0, 1.0, {"A": counts}, scales={"A": Scale(0.01, 1.0)})
    assert lowest_and_highest(lost, "A") == pytest.approx((-2.0, 1.0))
    volts = Block(0, 1.0, {"A": np.array([np.nan, -0.5, 0.25], dtype=np.float32)})
    assert lowest_and_highest(volts, "A") == pytest.approx((-0.5, 0.25))
    gone = Block(0, 1.0, {"A": np.array([LOST, LOST], dtype=np.int16)}, scales={"A": Scale(1)})
    assert lowest_and_highest(gone, "A") is None


def test_the_drivers_overflow_flags_name_channels_by_their_bits():
    assert over_range(0b1010, ["A", "B", "C", "D"]) == {"B", "D"}
    assert over_range(0b1, ["B", "D0", "port0"]) == frozenset(), "only the channels given"


def test_the_window_says_so_and_marks_the_channel(window):
    """Through the window, as an instrument's block arrives."""
    window.choose("demo")
    window.instrument_view.open.click()
    unit = window.session.units["demo"]
    key = "A"  # the demo's sine, of ±2 V
    over = Block(0, 1000.0, {key: np.zeros(4, np.float32)}, over=frozenset({key}))
    window._on_block(unit, over)
    assert "is over its range at ±2 V: " in window.log.toPlainText()
    assert window.session.range_marks[unit.id(key)][0] == OVER
    view = window.panes.view(window.panes.instances("scope")[0])
    item = view.channel_list._items[unit.id(key)]
    assert item.text(4).startswith("Over range")
    # A new run starts with nothing said.
    window._forget_ranges(unit)
    assert window.session.range_marks == {}
    assert not item.text(4).startswith("Over range")


def test_a_suggestion_gives_the_scale_and_the_range_of_both(window, monkeypatch):
    """As the list of scales has them, so that the one named can be found there."""
    from tests.test_picoscope2000 import FakeLibrary

    monkeypatch.setattr(picoscope2000, "load_library", FakeLibrary)  # the DLL is not on CI
    window.choose("demo")
    window.instrument_view.open.click()
    scope = picoscope2000.PicoScope2000(None, {"scale_a": 2.0})
    channel = scope.channels()[0]
    scale, full = scope.finer("A")[1]
    labels = [
        f"{label} {aside}"
        for s in scope.settings_offered()
        if s.key == "scale_a"
        for (_v, label), aside in zip(s.choices, s.asides, strict=True)
    ]
    assert channel.scale in labels and scale in labels and full == 2.0
    change = Change(FINER, "A", channel.full_scale, scale, 0.11)
    window._on_ranges(window.session.units["demo"], {"A": channel}, [change])
    said = window.log.toPlainText()
    assert "11% of its range at 2 V/div (±10 V): 500 mV/div (±2 V) would read it" in said
