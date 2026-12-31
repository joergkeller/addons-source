# Copyright (C) 2026 Jörg Keller
#
# This program is free software; you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation; either version 2 of the License, or
# (at your option) any later version.
#

"""Map pointer positions and mouse clicks to persons in a laid-out tree."""

from collections.abc import Mapping
from typing import TypeVar

from descendant_layout import PlacementKey, Rect

LEFT_BUTTON = 1
Key = TypeVar("Key", bound=PlacementKey)


def person_at(
    nodes: Mapping[Key, Rect],
    x: float,
    y: float,
) -> Key | None:
    """Return the handle of the person box containing ``(x, y)``, if any."""
    for handle, (left, top, width, height) in nodes.items():
        if left <= x <= left + width and top <= y <= top + height:
            return handle
    return None


def scroll_to_rect(
    rect, horizontal_adjustment, vertical_adjustment, margin=10
):
    """Scroll to place a rectangle's upper-left corner near the viewport edge."""
    for start, adjustment in zip(
        rect[:2], (horizontal_adjustment, vertical_adjustment), strict=False
    ):
        lower = adjustment.get_lower()
        maximum = max(
            lower, adjustment.get_upper() - adjustment.get_page_size()
        )
        adjustment.set_value(min(max(start - margin, lower), maximum))


class PersonClickTracker:
    """
    Detect a left click on a person box.

    A click counts only when the left button is pressed and released on the
    same person, like a click on a Pedigree view person widget.
    """

    def __init__(self):
        self._pressed: PlacementKey | None = None

    def press(self, button: int, handle: PlacementKey | None) -> None:
        self._pressed = handle if button == LEFT_BUTTON else None

    def release(
        self, button: int, handle: PlacementKey | None
    ) -> PlacementKey | None:
        """Return the clicked person's handle, or None if it was no click."""
        pressed, self._pressed = self._pressed, None
        if button == LEFT_BUTTON and handle is not None and handle == pressed:
            return handle
        return None

    def reset(self) -> None:
        self._pressed = None
