# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 davhodg
"""Whether each channel's range suits what it reads: over it, or too big for it.

Over its range, a channel reads the top or the bottom of it and nothing beyond,
so the signal is cut off. The instrument says so, block by block; this says so
once, when it starts, and once when it has been within its range a while.

A range far bigger than the signal reads it in coarse steps: on a scope with
256 of them, a signal that spans a fifth of the range has about fifty. A
smaller range would read it in finer ones -- but only if what is being read is
a signal and not the noise of an input with nothing on it, which a smaller
range would only show larger. So nothing is suggested until the channel has
spanned a sixteenth of its range or more in each of three seconds running, and
all of that would fit within most of a smaller range: the finest such is
named. It is said once for each range, and never acted on: the range is
somebody's choice.
"""

from __future__ import annotations

import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass

import numpy as np

from pyscopegui.backends.base import ANALOG, LOST, Block, Channel

#: How long a channel has to be within its range, after being over it, for
#: that to be said: a signal that goes over now and then is over, not back.
WITHIN_S = 2.0
#: Each stretch the signal is looked at over, and how many running it has to
#: be a signal in, before a smaller range is suggested.
STRETCH_S = 1.0
STRETCHES = 3
#: What counts as a signal, as a share of the whole range from bottom to top:
#: a sixteenth is sixteen of an 8-bit scope's 256 steps, where the noise of an
#: input with nothing on it is a few.
SIGNAL_SHARE = 1 / 16
#: How much of the next smaller range the signal may fill and it still be
#: suggested: room to spare, for a signal that grows a little.
FITS_SHARE = 0.8

#: Over its range; within it again; a smaller range would do; and a range
#: changed since a smaller one was suggested, so the suggestion is done with.
OVER, WITHIN, FINER, CHANGED = "over", "within", "finer", "changed"


@dataclass(frozen=True)
class Change:
    """Something to say about a channel's range."""

    #: OVER, WITHIN, FINER or CHANGED.
    kind: str
    key: str
    #: The most the channel reads either side of its middle, as it is set.
    full_scale: float
    #: For FINER: the scale suggested, as it is called -- "200 mV/div (±1 V)" --
    #: and how much of the range the signal reaches now, as a share.
    scale: str = ""
    share: float = 0.0


@dataclass
class _Watched:
    full_scale: float
    over: bool = False
    last_over: float = 0.0
    #: The stretch being looked at: when it started, and the lowest and
    #: highest read in it. None for nothing read yet.
    started: float = 0.0
    low: float | None = None
    high: float | None = None
    #: The stretches looked at, newest last: (lowest, highest).
    stretches: deque = None  # type: ignore[assignment]
    suggested: bool = False

    def __post_init__(self) -> None:
        self.stretches = deque(maxlen=STRETCHES)

    def forget_stretches(self, now: float) -> None:
        self.stretches.clear()
        self.started, self.low, self.high = now, None, None


class RangeWatch:
    """Looks at one instrument's blocks as they come, for what to say about
    each channel's range."""

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._watched: dict[str, _Watched] = {}

    def forget(self) -> None:
        """Start again: a new run, or new channels."""
        self._watched = {}

    def over(self) -> set[str]:
        """The channels over their range now."""
        return {key for key, watched in self._watched.items() if watched.over}

    def examine(
        self,
        block: Block,
        channels: dict[str, Channel],
        finer: Callable[[str], list[tuple[str, float]]],
    ) -> list[Change]:
        """What there is to say, having seen this block."""
        now = self._clock()
        changes: list[Change] = []
        for key, channel in channels.items():
            if channel.kind != ANALOG or channel.full_scale <= 0 or key not in block.data:
                continue
            watched = self._watched.get(key)
            if watched is None or watched.full_scale != channel.full_scale:
                # A range of its own, and a fresh look at what suits it.
                if watched is not None and watched.over:
                    changes.append(Change(WITHIN, key, channel.full_scale))
                if watched is not None and watched.suggested:
                    changes.append(Change(CHANGED, key, channel.full_scale))
                watched = self._watched[key] = _Watched(channel.full_scale, started=now)
            changes += self._over(watched, key, key in block.over, now)
            if watched.over:
                watched.forget_stretches(now)
                continue
            change = self._finer(watched, key, block, channel, finer, now)
            if change is not None:
                changes.append(change)
        return changes

    @staticmethod
    def _over(watched: _Watched, key: str, over: bool, now: float) -> list[Change]:
        if over:
            watched.last_over = now
            if not watched.over:
                watched.over = True
                return [Change(OVER, key, watched.full_scale)]
        elif watched.over and now - watched.last_over >= WITHIN_S:
            watched.over = False
            return [Change(WITHIN, key, watched.full_scale)]
        return []

    def _finer(
        self,
        watched: _Watched,
        key: str,
        block: Block,
        channel: Channel,
        finer: Callable[[str], list[tuple[str, float]]],
        now: float,
    ) -> Change | None:
        reach = lowest_and_highest(block, key)
        if reach is None:
            return None
        low, high = reach
        watched.low = low if watched.low is None else min(watched.low, low)
        watched.high = high if watched.high is None else max(watched.high, high)
        if now - watched.started < STRETCH_S:
            return None
        watched.stretches.append((watched.low, watched.high))
        watched.started, watched.low, watched.high = now, None, None
        if watched.suggested or len(watched.stretches) < STRETCHES:
            return None
        signal = SIGNAL_SHARE * 2 * watched.full_scale
        if any(high - low < signal for low, high in watched.stretches):
            return None  # noise, or a signal only now and then
        middle = channel.middle
        lowest = min(low for low, _high in watched.stretches)
        highest = max(high for _low, high in watched.stretches)
        reaches = max(highest - middle, middle - lowest)
        # The finest that holds it with room to spare, so that one change does.
        fits = [scale for scale, full in finer(key) if reaches <= FITS_SHARE * full]
        if not fits:
            return None
        scale = fits[-1]
        watched.suggested = True
        return Change(FINER, key, watched.full_scale, scale, reaches / watched.full_scale)


def lowest_and_highest(block: Block, key: str) -> tuple[float, float] | None:
    """The lowest and the highest a channel read in a block, in its unit:
    worked out from its counts where it came as counts, which is quick."""
    samples = block.data[key]
    if not len(samples):
        return None
    scale = block.scales.get(key)
    if scale is None:
        if not np.isfinite(samples).any():
            return None
        return float(np.nanmin(samples)), float(np.nanmax(samples))
    low, high = int(samples.min()), int(samples.max())
    if low == LOST:
        kept = samples[samples != LOST]
        if not len(kept):
            return None
        low = int(kept.min())
    return low * scale.per_count - scale.offset, high * scale.per_count - scale.offset
