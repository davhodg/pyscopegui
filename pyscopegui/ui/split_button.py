# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 davhodg
"""The keys for what is under the arrow of a button that has one beside it.

Qt gives the arrow of such a button no key of its own: Space presses the
button, and what is under the arrow was left to the mouse. Alt+Down or F4
opens it, as they open the list of a drop-down.
"""

from __future__ import annotations

from PySide6.QtCore import QEvent, QObject, Qt
from PySide6.QtWidgets import QToolButton

KEYS = "Alt+Down or F4"


def opens(event: QEvent) -> bool:
    """Whether a key pressed is one that opens what is under the arrow."""
    if event.type() != QEvent.KeyPress:
        return False
    alt = event.modifiers() & Qt.AltModifier
    if event.key() == Qt.Key_F4:
        return not alt  # Alt+F4 closes the window
    return bool(alt) and event.key() in (Qt.Key_Down, Qt.Key_Up)


class _ArrowKeys(QObject):
    def eventFilter(self, button: QObject, event: QEvent) -> bool:
        if isinstance(button, QToolButton) and button.menu() is not None and opens(event):
            button.showMenu()
            return True
        return False


_keys: _ArrowKeys | None = None


def give_keys(button: QToolButton) -> QToolButton:
    """Have the keys open what is under this button's arrow. The button."""
    global _keys
    if _keys is None:
        _keys = _ArrowKeys()
    button.installEventFilter(_keys)
    return button
