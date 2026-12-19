# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 davhodg
"""A colour, in a shade that can be made out against what is behind it.

A scope's channels are drawn in the colours that scope draws them in, and
those were chosen for its black screen: its yellow is all but lost on white.
So the hue is kept, which is what says which channel it is, and it is made
darker on a light background, or lighter on a dark one, only as far as it
has to be. One that can be made out already is left as it is.
"""

from __future__ import annotations

from functools import lru_cache

from PySide6.QtGui import QColor

#: The least contrast that a line needs to be made out, and text to be read:
#: the Web Content Accessibility Guidelines' figures.
LINE, TEXT = 3.0, 4.5
#: How finely the lightness is tried, from 0 to 1.
STEPS = 100


def _luminance(colour: QColor) -> float:
    parts = [
        c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
        for c in (colour.redF(), colour.greenF(), colour.blueF())
    ]
    return 0.2126 * parts[0] + 0.7152 * parts[1] + 0.0722 * parts[2]


def contrast(one: QColor | str, other: QColor | str) -> float:
    """From 1, no difference at all, to 21, black on white."""
    low, high = sorted(_luminance(QColor(c)) for c in (one, other))
    return (high + 0.05) / (low + 0.05)


def against(colour: QColor | str, background: QColor | str, least: float = LINE) -> str:
    """This colour, or the nearest shade of it that can be made out on this background."""
    return _against(QColor(colour).name(), QColor(background).name(), least)


@lru_cache(maxsize=512)
def _against(colour: str, background: str, least: float) -> str:
    if contrast(colour, background) >= least:
        return colour
    hue, saturation, lightness, _alpha = QColor(colour).getHslF()
    darker = contrast("#000000", background) >= contrast("#ffffff", background)
    end = 0.0 if darker else 1.0
    for step in range(1, STEPS + 1):
        tried = QColor.fromHslF(
            max(hue, 0.0), saturation, lightness + (end - lightness) * step / STEPS
        ).name()
        if contrast(tried, background) >= least:
            return tried
    return "#000000" if darker else "#ffffff"
