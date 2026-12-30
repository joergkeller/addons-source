# Copyright (C) 2026 Jörg Keller
#
# This program is free software; you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation; either version 2 of the License, or
# (at your option) any later version.
#

import sys
import unittest
from pathlib import Path

ADDON_DIR = str(Path(__file__).resolve().parent.parent)
if ADDON_DIR not in sys.path:
    sys.path.insert(0, ADDON_DIR)

from hit_testing import (
    LEFT_BUTTON,
    PersonClickTracker,
    person_at,
    scroll_to_rect,
)

NODES = {
    "root": (10, 10, 120, 40),
    "child": (200, 10, 120, 40),
}


class TestPersonAt(unittest.TestCase):
    def test_point_inside_box_returns_person(self):
        self.assertEqual(person_at(NODES, 50, 30), "root")
        self.assertEqual(person_at(NODES, 250, 30), "child")

    def test_box_edges_are_inside(self):
        self.assertEqual(person_at(NODES, 10, 10), "root")
        self.assertEqual(person_at(NODES, 130, 50), "root")

    def test_background_returns_none(self):
        self.assertIsNone(person_at(NODES, 160, 30))
        self.assertIsNone(person_at({}, 50, 30))


class TestPersonClickTracker(unittest.TestCase):
    def setUp(self):
        self.tracker = PersonClickTracker()

    def test_left_press_and_release_on_same_person_activates_it(self):
        self.tracker.press(LEFT_BUTTON, "child")

        self.assertEqual(self.tracker.release(LEFT_BUTTON, "child"), "child")

    def test_release_on_other_person_does_nothing(self):
        self.tracker.press(LEFT_BUTTON, "root")

        self.assertIsNone(self.tracker.release(LEFT_BUTTON, "child"))

    def test_release_without_press_does_nothing(self):
        self.assertIsNone(self.tracker.release(LEFT_BUTTON, "child"))

    def test_background_click_does_nothing(self):
        self.tracker.press(LEFT_BUTTON, None)

        self.assertIsNone(self.tracker.release(LEFT_BUTTON, None))

    def test_other_buttons_do_nothing(self):
        self.tracker.press(3, "child")

        self.assertIsNone(self.tracker.release(3, "child"))

    def test_click_is_consumed_by_release(self):
        self.tracker.press(LEFT_BUTTON, "child")
        self.tracker.release(LEFT_BUTTON, "child")

        self.assertIsNone(self.tracker.release(LEFT_BUTTON, "child"))

    def test_reset_cancels_pending_press(self):
        self.tracker.press(LEFT_BUTTON, "child")
        self.tracker.reset()

        self.assertIsNone(self.tracker.release(LEFT_BUTTON, "child"))


class TestScrollToRect(unittest.TestCase):
    class Adjustment:
        def __init__(self, upper, page_size, lower=0):
            self.upper = upper
            self.page_size = page_size
            self.lower = lower
            self.value = None

        def get_lower(self):
            return self.lower

        def get_upper(self):
            return self.upper

        def get_page_size(self):
            return self.page_size

        def set_value(self, value):
            self.value = value

    def test_scrolls_root_into_view_and_clamps_at_viewport_end(self):
        horizontal = self.Adjustment(upper=1900, page_size=500)
        vertical = self.Adjustment(upper=940, page_size=200)

        scroll_to_rect((1690, 850, 200, 80), horizontal, vertical)

        self.assertEqual(horizontal.value, 1400)
        self.assertEqual(vertical.value, 740)

    def test_near_origin_keeps_scroll_at_lower_bound(self):
        horizontal = self.Adjustment(upper=1900, page_size=500)
        vertical = self.Adjustment(upper=940, page_size=200)

        scroll_to_rect((10, 10, 200, 80), horizontal, vertical)

        self.assertEqual(horizontal.value, 0)
        self.assertEqual(vertical.value, 0)


if __name__ == "__main__":
    unittest.main()
