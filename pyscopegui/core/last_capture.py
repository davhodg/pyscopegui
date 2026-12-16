# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 davhodg
"""What was on the plot when pyscopegui was closed, kept in the workspace for next time.

Closing is the wrong moment to ask anything: the window may be going because
Windows is shutting down, and a question then holds that up or is cut off. So
what is held is kept without asking, as pyscopegui's own capture files, one
for each instrument, in a folder of the workspace's own; and opened again,
as captures are, the next time that workspace is.

Anything up to LIMIT, as it is held, is kept whole: every Rigol or Tektronix
sweep, and most PicoScope runs. A longer stream is cut to its newest part
that fits, which is the part most likely wanted, and never shorter than the
plot shows, so that a trigger on the screen is in it. What was cut is said
when it is opened. Tools > Settings > Last capture can have pyscopegui ask
about a long one instead, keep only one that fits, or keep nothing.

A close with nothing new on the plot leaves what was kept before, so that
looking at it and closing again does not lose it.
"""

from __future__ import annotations

import json
import shutil
from collections.abc import Callable
from pathlib import Path

#: In the workspace's folder: the files, and a note of what was cut.
FOLDER = "last capture"
NOTE = "kept.json"
#: The most kept without a word, as it is held: what a file of it starts from,
#: before it is compressed. Decimal, as the memory button says sizes.
LIMIT = 200_000_000

#: Where the choice is saved, and the choices.
KEY = "capture.keep_last"
NEWEST, ASK, SMALL, OFF = "newest", "ask", "small", "off"
CHOICES = (
    (NEWEST, "Keep it, the newest 200 MB of a longer one"),
    (ASK, "Keep it, asking first about one over 200 MB"),
    (SMALL, "Keep it only when it is under 200 MB"),
    (OFF, "Do not keep it"),
)
TIP = (
    "What is on the plot when pyscopegui is closed is kept in the workspace, and\n"
    "opened again the next time it is. Up to 200 MB, as it is held, is kept whole:\n"
    "every Rigol or Tektronix sweep, and most PicoScope runs. A longer stream is\n"
    "cut to its newest part, never shorter than the plot shows, and the Event Log\n"
    "says so when it is opened. Captures opened from files are not kept again."
)


def chosen(saved: object) -> str:
    """The choice saved, or the default for anything that is not one."""
    return saved if saved in dict(CHOICES) else NEWEST


def folder(workspace_dir: Path) -> Path:
    return workspace_dir / FOLDER


def newest_fitting(count: int, each: float, limit: float, least: int) -> int:
    """How many of the oldest of ``count`` samples to leave out, ``each`` of them
    ``each`` bytes, so that the rest come to no more than ``limit``.

    ``least`` is how many samples the plot shows: the part kept is never
    shorter than that, if there are as many, even if it then comes to more
    than ``limit``, so that what was on the screen is kept whole.
    """
    if count <= 0 or each <= 0:
        return 0
    # Rounded down: the part kept comes to no more than the limit, not just over it.
    fits = max(int(limit // each), min(least, count))
    return max(0, count - fits)


def replace(where: Path, write: Callable[[Path], list[Path]], cut: list[str]) -> list[Path]:
    """Keep what ``write`` writes into a folder in place of what was kept before.

    Written beside it first, and put in its place only once it is all
    there: a close that fails or is cancelled part way leaves the last one
    as it was. The files kept, and ``cut`` -- what was left out, in words --
    saved beside them, to be said when they are opened: on its own, when
    nothing could be kept, so that the one before is not opened instead.
    """
    fresh = where.with_name(where.name + ".new")
    shutil.rmtree(fresh, ignore_errors=True)
    fresh.mkdir(parents=True)
    try:
        written = write(fresh)
    except BaseException:
        shutil.rmtree(fresh, ignore_errors=True)
        raise
    if not written and not cut:
        shutil.rmtree(fresh, ignore_errors=True)
        return []
    (fresh / NOTE).write_text(json.dumps({"cut": cut}, indent=2), encoding="utf-8")
    shutil.rmtree(where, ignore_errors=True)
    fresh.replace(where)
    return [where / path.name for path in written]


def kept(where: Path) -> tuple[list[Path], list[str]]:
    """The capture files kept, by name, and what was said to have been cut from them."""
    if not where.is_dir():
        return [], []
    files = sorted(path for path in where.iterdir() if path.suffix == ".pyscp")
    try:
        cut = json.loads((where / NOTE).read_text(encoding="utf-8")).get("cut", [])
    except (OSError, ValueError, AttributeError):
        cut = []
    return files, [said for said in cut if isinstance(said, str)] if isinstance(cut, list) else []


def is_kept(path: object, where: Path) -> bool:
    """Whether a capture file is one kept here, as a file instrument's path says."""
    if not isinstance(path, str) or not path:
        return False
    try:
        return Path(path).resolve().parent == where.resolve()
    except OSError:
        return False
