# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 davhodg
"""What every dialog of pyscopegui's own is made from.

It opens tall enough for what is in it, with the keyboard on the first thing
in it, and Tab takes its buttons in the order they are on screen. Qt does none
of these by itself: buttons made before the form above them are met first, and
a row of buttons is laid out by the platform's custom while Tab keeps to the
order they were made in.
"""

from __future__ import annotations

import itertools

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QDialogButtonBox, QWidget


class Dialog(QDialog):
    """Asks Qt for its size and layout by name, as some dialogs have a ``width`` or a
    ``layout`` of their own."""

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if event.spontaneous() or QWidget.layout(self) is None:
            return  # back from being minimised
        self._make_room()
        boxes = self.findChildren(QDialogButtonBox)
        for box in boxes:
            across = sorted(box.buttons(), key=lambda button: button.x())
            for before, after in itertools.pairwise(across):
                QWidget.setTabOrder(before, after)
        if self.focusWidget() is None and (first := self._first(boxes)) is not None:
            first.setFocus(Qt.TabFocusReason)

    def _make_room(self) -> None:
        """As tall and as wide as its contents need, and no more than the screen."""
        layout = QWidget.layout(self)
        layout.activate()
        now = self.size()
        width = max(now.width(), layout.totalMinimumSize().width())
        height = layout.totalMinimumSize().height()
        if layout.hasHeightForWidth():
            height = layout.totalHeightForWidth(width)
        room = self.screen().availableGeometry()
        wanted = (min(width, room.width()), min(max(now.height(), height), room.height()))
        if wanted != (now.width(), now.height()):
            self.resize(*wanted)
            layout.activate()  # placed now, as the buttons' order is read from where they are

    def _first(self, boxes: list[QDialogButtonBox]) -> QWidget | None:
        """The first thing Tab stops at that is not one of the dialog's own buttons."""
        at = self.nextInFocusChain()
        while at is not None and at is not self:
            if (
                at.focusPolicy() & Qt.TabFocus
                and at.isVisibleTo(self)
                and at.isEnabledTo(self)
                and not any(box.isAncestorOf(at) for box in boxes)
            ):
                return at
            at = at.nextInFocusChain()
        return None
