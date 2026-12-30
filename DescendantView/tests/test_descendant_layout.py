# Copyright (C) 2026 Jörg Keller
#
# This program is free software; you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation; either version 2 of the License, or
# (at your option) any later version.
#

import unittest
import sys
from itertools import product
from pathlib import Path

ADDON_DIR = str(Path(__file__).resolve().parent.parent)
if ADDON_DIR not in sys.path:
    sys.path.insert(0, ADDON_DIR)

from descendant_layout import (
    FAMILY_GAP,
    LEVEL_GAP,
    MARGIN,
    MARRIAGE_PADDING,
    PARTNER_LINE_OFFSET,
    PARTNER_GAP,
    SIBLING_GAP,
    Rect,
    Segment,
    add_parent_generation,
    direction_name,
    layout_descendant_tree,
    marriage_label_rects,
    orthogonal_routes,
    parent_placement_key,
    pedigree_person_box_size,
    person_box_options,
    partner_placement_key,
    partnership_routes,
)
from descendant_tree import build_descendant_tree, build_parent_families
from tests.fakes import FakeDb, FakeFamily, FakePerson


class TestDirectionName(unittest.TestCase):
    def test_config_values_map_to_directions(self):
        self.assertEqual(
            [direction_name(value) for value in range(4)],
            [
                "vertical-down",
                "vertical-up",
                "horizontal-right",
                "horizontal-left",
            ],
        )

    def test_unknown_config_value_falls_back_to_horizontal_right(self):
        self.assertEqual(direction_name(99), "horizontal-right")


class TestPersonBoxOptions(unittest.TestCase):
    def test_compact_details_follow_fixed_root_relative_levels(self):
        expected = [
            (3, True),
            (3, True),
            (3, True),
            (2, False),
            (1, False),
            (1, False),
            (1, False),
            (1, False),
        ]
        self.assertEqual(
            [person_box_options(1, depth) for depth in range(8)], expected
        )

    def test_standard_is_unchanged_and_expanded_adds_places_throughout(self):
        for style, lines in ((0, 3), (2, 5)):
            for depth in range(8):
                with self.subTest(style=style, depth=depth):
                    self.assertEqual(
                        person_box_options(style, depth), (lines, True)
                    )


class TestOrthogonalLayout(unittest.TestCase):
    def setUp(self):
        people = {
            "root": FakePerson("root", ["family"]),
            "left": FakePerson("left"),
            "right": FakePerson("right"),
        }
        families = {"family": FakeFamily("family", ["left", "right"])}
        tree = build_descendant_tree(FakeDb(people, families), "root", 3)
        assert tree is not None
        self.tree = tree

    def test_children_follow_layout_direction(self):
        for direction, axis, forward in (
            ("horizontal-right", 0, True),
            ("horizontal-left", 0, False),
            ("vertical-down", 1, True),
            ("vertical-up", 1, False),
        ):
            with self.subTest(direction=direction):
                nodes = layout_descendant_tree(self.tree, direction)
                root = nodes["root"]
                for handle in ("left", "right"):
                    child = nodes[handle]
                    if forward:
                        self.assertGreater(child[axis], root[axis])
                    else:
                        self.assertLess(
                            child[axis] + child[axis + 2], root[axis]
                        )

    def test_layout_uses_pedigree_minimum_box_width(self):
        nodes = layout_descendant_tree(self.tree, "horizontal-right")

        for rect in nodes.values():
            self.assertGreaterEqual(rect[2], 120)
            self.assertGreaterEqual(rect[3], 25)

    def test_person_box_includes_text_and_photo_without_overlap(self):
        width, height = pedigree_person_box_size(
            text_width=180,
            text_height=45,
            image_width=56,
            image_height=56,
        )

        self.assertEqual(width, 248)
        self.assertGreaterEqual(height, 60)

    def test_routes_have_no_diagonal_segments(self):
        for direction in (
            "horizontal-right",
            "horizontal-left",
            "vertical-down",
            "vertical-up",
        ):
            with self.subTest(direction=direction):
                nodes = layout_descendant_tree(self.tree, direction)
                routes = orthogonal_routes(self.tree, nodes, direction)

                self.assertTrue(routes)
                for route in routes:
                    for x1, y1, x2, y2 in route:
                        self.assertTrue(x1 == x2 or y1 == y2)


class TestMeasuredLayout(unittest.TestCase):
    """Layout must use the measured box sizes, compactly and without overlap."""

    def setUp(self):
        people = {
            "root": FakePerson("root", ["f1"]),
            "a": FakePerson("a", ["f2"]),
            "b": FakePerson("b"),
            "a1": FakePerson("a1"),
            "a2": FakePerson("a2"),
            "a3": FakePerson("a3"),
        }
        families = {
            "f1": FakeFamily("f1", ["a", "b"]),
            "f2": FakeFamily("f2", ["a1", "a2", "a3"]),
        }
        tree = build_descendant_tree(FakeDb(people, families), "root", 3)
        assert tree is not None
        self.tree = tree
        self.sizes = {handle: (220, 70) for handle in people}
        self.sizes["root"] = (160, 140)

    @staticmethod
    def _overlap(r1, r2):
        return (
            r1[0] < r2[0] + r2[2]
            and r2[0] < r1[0] + r1[2]
            and r1[1] < r2[1] + r2[3]
            and r2[1] < r1[1] + r1[3]
        )

    def test_measured_sizes_are_used(self):
        nodes = layout_descendant_tree(
            self.tree, "horizontal-right", self.sizes
        )

        self.assertEqual(nodes["a1"][2:], (220, 70))
        self.assertEqual(nodes["root"][2:], (160, 140))

    def test_no_boxes_overlap_in_any_direction(self):
        for direction in (
            "horizontal-right",
            "horizontal-left",
            "vertical-down",
            "vertical-up",
        ):
            nodes = layout_descendant_tree(self.tree, direction, self.sizes)
            rects = list(nodes.values())
            for i, r1 in enumerate(rects):
                for r2 in rects[i + 1 :]:
                    self.assertFalse(self._overlap(r1, r2), direction)

    def test_last_generation_siblings_use_compact_gap(self):
        nodes = layout_descendant_tree(
            self.tree, "horizontal-right", self.sizes
        )

        a1, a2, a3 = nodes["a1"], nodes["a2"], nodes["a3"]
        self.assertEqual(a2[1] - (a1[1] + a1[3]), SIBLING_GAP)
        self.assertEqual(a3[1] - (a2[1] + a2[3]), SIBLING_GAP)

    def test_vertical_last_generation_siblings_use_compact_gap(self):
        nodes = layout_descendant_tree(self.tree, "vertical-down", self.sizes)

        a1, a2 = nodes["a1"], nodes["a2"]
        self.assertEqual(a2[0] - (a1[0] + a1[2]), SIBLING_GAP)

    def test_parent_is_centered_on_its_children(self):
        nodes = layout_descendant_tree(
            self.tree, "horizontal-right", self.sizes
        )

        a, a1, a3 = nodes["a"], nodes["a1"], nodes["a3"]
        children_center = (a1[1] + a1[3] / 2 + a3[1] + a3[3] / 2) / 2
        self.assertAlmostEqual(a[1] + a[3] / 2, children_center, delta=1)

    def test_generation_columns_do_not_overlap_wide_boxes(self):
        nodes = layout_descendant_tree(
            self.tree, "horizontal-right", self.sizes
        )

        self.assertGreater(nodes["a"][0], nodes["root"][0] + nodes["root"][2])
        self.assertGreater(nodes["a1"][0], nodes["a"][0] + nodes["a"][2])

    def test_spouse_and_family_gaps_follow_relationships(self):
        people = {
            "root": FakePerson("root", ["f1", "f2"]),
            "a": FakePerson("a"),
            "b": FakePerson("b", ["childless"]),
            "c": FakePerson("c"),
            "d": FakePerson("d"),
            "e": FakePerson("e"),
            "f": FakePerson("f"),
            "partner": FakePerson("partner"),
        }
        families = {
            "f1": FakeFamily("f1", ["a", "b", "c", "d"], "root"),
            "f2": FakeFamily("f2", ["e", "f"], "root"),
            "childless": FakeFamily("childless", [], "b", "partner"),
        }
        tree = build_descendant_tree(FakeDb(people, families), "root", 2)
        assert tree is not None

        for direction in (
            "horizontal-right",
            "horizontal-left",
            "vertical-down",
            "vertical-up",
        ):
            with self.subTest(direction=direction):
                nodes = layout_descendant_tree(
                    tree, direction, show_spouses=True
                )
                index = 1 if direction.startswith("horizontal") else 0
                size_index = 3 if index == 1 else 2

                def gap(first, second):
                    return nodes[second][index] - (
                        nodes[first][index] + nodes[first][size_index]
                    )

                partner_key = partner_placement_key("b", "childless")
                self.assertEqual(gap("a", "b"), PARTNER_GAP)
                self.assertEqual(gap("b", partner_key), PARTNER_GAP)
                self.assertEqual(gap(partner_key, "c"), PARTNER_GAP)
                self.assertEqual(gap("c", "d"), SIBLING_GAP)
                self.assertEqual(gap("d", "e"), FAMILY_GAP)
                self.assertEqual(gap("e", "f"), SIBLING_GAP)

                hidden = layout_descendant_tree(
                    tree, direction, show_spouses=False
                )
                self.assertNotIn(partner_key, hidden)
                self.assertEqual(
                    hidden["c"][index]
                    - (hidden["b"][index] + hidden["b"][size_index]),
                    SIBLING_GAP,
                )

    def test_hidden_spouses_route_children_from_parent_box(self):
        people = {
            "root": FakePerson("root", ["family"]),
            "partner": FakePerson("partner"),
            "child": FakePerson("child"),
        }
        families = {
            "family": FakeFamily("family", ["child"], "root", "partner")
        }
        tree = build_descendant_tree(FakeDb(people, families), "root", 2)
        assert tree is not None

        for direction in (
            "horizontal-right",
            "horizontal-left",
            "vertical-down",
            "vertical-up",
        ):
            with self.subTest(direction=direction):
                nodes = layout_descendant_tree(
                    tree, direction, show_spouses=False
                )
                routes = orthogonal_routes(
                    tree, nodes, direction, show_spouses=False
                )
                x, y, width, height = nodes["root"]
                expected = {
                    "horizontal-right": (x + width, y + height // 2),
                    "horizontal-left": (x, y + height // 2),
                    "vertical-down": (x + width // 2, y + height),
                    "vertical-up": (x + width // 2, y),
                }[direction]
                self.assertNotIn(
                    partner_placement_key("root", "family"), nodes
                )
                self.assertEqual(routes[0][0][:2], expected)
                self.assertEqual(
                    partnership_routes(tree, nodes, direction), []
                )

    def test_families_of_one_person_have_separate_child_branches(self):
        for counts in ((5, 1), (1, 5), (1, 3, 1)):
            people = {
                "root": FakePerson(
                    "root", [f"f{index}" for index in range(len(counts))]
                )
            }
            families = {}
            for index, count in enumerate(counts):
                family = f"f{index}"
                children = [f"c{index}-{child}" for child in range(count)]
                people[f"p{index}"] = FakePerson(f"p{index}")
                people.update({child: FakePerson(child) for child in children})
                families[family] = FakeFamily(
                    family, children, "root", f"p{index}"
                )
            tree = build_descendant_tree(FakeDb(people, families), "root", 2)
            assert tree is not None
            for direction in (
                "horizontal-right",
                "horizontal-left",
                "vertical-down",
                "vertical-up",
            ):
                with self.subTest(counts=counts, direction=direction):
                    nodes = layout_descendant_tree(tree, direction, {}, True)
                    routes = orthogonal_routes(tree, nodes, direction, True)
                    axis = 1 if direction.startswith("horizontal") else 0
                    spans = []
                    for family, route in zip(tree.families, routes):
                        partner = nodes[
                            partner_placement_key("root", family.handle)
                        ]
                        children = [
                            nodes[child.handle] for child in family.children
                        ]
                        low = children[0][axis]
                        high = children[-1][axis] + children[-1][axis + 2]
                        self.assertAlmostEqual(
                            partner[axis] + partner[axis + 2] / 2,
                            (low + high) / 2,
                            delta=1,
                        )
                        spans.append(
                            (
                                min(min(s[axis], s[axis + 2]) for s in route),
                                max(max(s[axis], s[axis + 2]) for s in route),
                                low,
                                high,
                            )
                        )
                    for first, second in zip(spans, spans[1:]):
                        self.assertLess(first[1], second[0])
                        self.assertEqual(second[2] - first[3], FAMILY_GAP)

    def test_partner_connectors_and_child_branches_in_all_directions(self):
        people = {
            "root": FakePerson("root", ["f1", "f2"]),
            "partner1": FakePerson("partner1"),
            "partner2": FakePerson("partner2"),
            "child1": FakePerson("child1"),
            "child2": FakePerson("child2"),
            "child3": FakePerson("child3"),
        }
        families = {
            "f1": FakeFamily("f1", ["child1", "child2"], "root", "partner1"),
            "f2": FakeFamily("f2", ["child3"], "root", "partner2"),
        }
        tree = build_descendant_tree(FakeDb(people, families), "root", 3)
        assert tree is not None
        sizes = {
            "root": (161, 67),
            "partner1": (240, 98),
            "partner2": (181, 81),
        }

        for direction in (
            "horizontal-right",
            "horizontal-left",
            "vertical-down",
            "vertical-up",
        ):
            with self.subTest(direction=direction):
                nodes = layout_descendant_tree(tree, direction, sizes, True)
                routes = orthogonal_routes(tree, nodes, direction, True)
                dotted = partnership_routes(tree, nodes, direction)
                self.assertEqual(len(routes), 2)
                self.assertEqual(len(dotted), 2)
                self.assertEqual(len(routes[0]), 4)
                self.assertEqual(len(routes[1]), 3)
                rects = list(nodes.values())
                for index, first in enumerate(rects):
                    for second in rects[index + 1 :]:
                        self.assertFalse(self._overlap(first, second))

                x, y, width, height = nodes["root"]
                for index, (solid, connector) in enumerate(
                    zip(routes, dotted), 1
                ):
                    sx, sy, sw, sh = nodes[
                        partner_placement_key("root", f"f{index}")
                    ]
                    start = connector[0][:2]
                    end = connector[-1][2:]
                    if direction.startswith("horizontal"):
                        self.assertEqual(
                            start,
                            (x + width // 2 + index * 4, y + height // 2),
                        )
                        self.assertEqual(
                            end,
                            (sx + sw // 2 + index * 4, sy + sh // 2),
                        )
                    else:
                        self.assertEqual(
                            start,
                            (x + width // 2, y + height // 2 + index * 4),
                        )
                        self.assertEqual(
                            end,
                            (sx + sw // 2, sy + sh // 2 + index * 4),
                        )

                    self.assertEqual(len(connector), 1)
                    x1, y1, x2, y2 = connector[0]
                    self.assertTrue(x1 == x2 or y1 == y2)
                    for sx1, sy1, sx2, sy2 in solid:
                        self.assertTrue(sx1 == sx2 or sy1 == sy2)

                    branch = solid[0][:2]
                    if direction.startswith("horizontal"):
                        self.assertEqual(branch, (x1, sy - 10))
                    else:
                        self.assertEqual(branch, (sx - 10, y1))

                    for child, segment in zip(
                        (["child1", "child2"] if index == 1 else ["child3"]),
                        solid[2:],
                    ):
                        cx, cy, cw, ch = nodes[child]
                        expected = {
                            "horizontal-right": (cx, cy + ch // 2),
                            "horizontal-left": (cx + cw, cy + ch // 2),
                            "vertical-down": (cx + cw // 2, cy),
                            "vertical-up": (cx + cw // 2, cy + ch),
                        }[direction]
                        self.assertEqual(segment[2:], expected)

    def test_horizontal_partner_group_boxes_use_common_measured_width(self):
        people = {
            "root": FakePerson("root", ["f1", "f2"]),
            "partner1": FakePerson("partner1"),
            "partner2": FakePerson("partner2"),
        }
        families = {
            "f1": FakeFamily("f1", [], "root", "partner1"),
            "f2": FakeFamily("f2", [], "root", "partner2"),
        }
        tree = build_descendant_tree(FakeDb(people, families), "root", 3)
        assert tree is not None
        sizes = {
            "root": (180, 40),
            "partner1": (260, 45),
            "partner2": (220, 50),
        }

        nodes = layout_descendant_tree(
            tree, "horizontal-right", sizes, show_spouses=True
        )

        self.assertEqual(nodes["root"][2], 260)
        self.assertEqual(nodes[partner_placement_key("root", "f1")][2], 260)
        self.assertEqual(nodes[partner_placement_key("root", "f2")][2], 260)

    def test_shared_family_uses_parent_specific_partner_and_label_keys(self):
        people = {
            "root": FakePerson("root", ["root-family"]),
            "cousin1": FakePerson("cousin1", ["shared-family"]),
            "cousin2": FakePerson("cousin2", ["shared-family"]),
            "child": FakePerson("child"),
        }
        families = {
            "root-family": FakeFamily(
                "root-family", ["cousin1", "cousin2"], "root"
            ),
            "shared-family": FakeFamily(
                "shared-family", ["child"], "cousin1", "cousin2"
            ),
        }
        tree = build_descendant_tree(FakeDb(people, families), "root", 4)
        assert tree is not None
        keys = {
            partner_placement_key("cousin1", "shared-family"),
            partner_placement_key("cousin2", "shared-family"),
        }
        marriage_sizes = {key: (100, 20) for key in keys}

        for direction in (
            "horizontal-right",
            "horizontal-left",
            "vertical-down",
            "vertical-up",
        ):
            with self.subTest(direction=direction):
                nodes = layout_descendant_tree(
                    tree,
                    direction,
                    show_spouses=True,
                    marriage_sizes=marriage_sizes,
                )
                labels = marriage_label_rects(
                    tree, nodes, direction, marriage_sizes
                )
                routes = partnership_routes(tree, nodes, direction, labels)
                routes += orthogonal_routes(
                    tree, nodes, direction, True, labels
                )

                self.assertEqual(keys.intersection(nodes), keys)
                self.assertEqual(keys.intersection(labels), keys)
                self.assertNotEqual(
                    nodes[partner_placement_key("cousin1", "shared-family")],
                    nodes[partner_placement_key("cousin2", "shared-family")],
                )
                label_rects = list(labels.values())
                for index, first in enumerate(label_rects):
                    for second in label_rects[index + 1 :]:
                        self.assertFalse(
                            TestMeasuredLayout._overlap(first, second)
                        )
                    for rect in nodes.values():
                        self.assertFalse(
                            TestMeasuredLayout._overlap(first, rect)
                        )
                    for route in routes:
                        for segment in route:
                            self.assertFalse(
                                TestMarriageLayout._crosses(segment, first)
                            )

    def test_single_child_routes_avoid_sibling_boxes(self):
        people = {
            "root": FakePerson("root", ["f1", "f2"]),
            "p1": FakePerson("p1"),
            "p2": FakePerson("p2"),
            "c1": FakePerson("c1"),
            "c2": FakePerson("c2"),
        }
        families = {
            "f1": FakeFamily("f1", ["c1"], "root", "p1"),
            "f2": FakeFamily("f2", ["c2"], "root", "p2"),
        }
        sizes = {
            "root": (250, 80),
            "p1": (130, 25),
            "p2": (140, 120),
            "c1": (150, 50),
            "c2": (275, 120),
        }
        tree = build_descendant_tree(FakeDb(people, families), "root", 2)
        assert tree is not None

        for direction in (
            "horizontal-right",
            "horizontal-left",
            "vertical-down",
            "vertical-up",
        ):
            with self.subTest(direction=direction):
                nodes = layout_descendant_tree(
                    tree, direction, sizes, show_spouses=True
                )
                routes = orthogonal_routes(tree, nodes, direction, True)

                for route in routes:
                    for segment in route:
                        for rect in nodes.values():
                            self.assertFalse(
                                TestMarriageLayout._crosses(segment, rect),
                                (direction, segment, rect),
                            )

    def test_single_child_routes_use_inter_generation_bus(self):
        people = {
            "root": FakePerson("root", ["family"]),
            "partner": FakePerson("partner"),
            "child": FakePerson("child"),
        }
        families = {
            "family": FakeFamily("family", ["child"], "root", "partner")
        }
        tree = build_descendant_tree(FakeDb(people, families), "root", 2)
        assert tree is not None

        for direction in (
            "horizontal-right",
            "horizontal-left",
            "vertical-down",
            "vertical-up",
        ):
            with self.subTest(direction=direction):
                nodes = layout_descendant_tree(
                    tree, direction, show_spouses=True
                )
                routes = orthogonal_routes(
                    tree, nodes, direction, show_spouses=True
                )
                self.assertEqual(len(routes), 1)
                self.assertEqual(len(routes[0]), 3)
                for x1, y1, x2, y2 in routes[0]:
                    self.assertTrue(x1 == x2 or y1 == y2)
                start_x, start_y, end_x, end_y = routes[0][0]
                child = nodes["child"]
                if direction.startswith("horizontal"):
                    expected_x = (
                        child[0]
                        if direction == "horizontal-right"
                        else child[0] + child[2]
                    )
                    self.assertEqual(end_y, start_y)
                    self.assertEqual(
                        routes[0][2][2:],
                        (expected_x, child[1] + child[3] // 2),
                    )
                    self.assertEqual(
                        start_x,
                        nodes["root"][0] + nodes["root"][2] // 2,
                    )
                else:
                    expected_y = (
                        child[1]
                        if direction == "vertical-down"
                        else child[1] + child[3]
                    )
                    self.assertEqual(end_x, start_x)
                    self.assertEqual(
                        routes[0][2][2:],
                        (child[0] + child[2] // 2, expected_y),
                    )
                    self.assertEqual(
                        start_y,
                        nodes["root"][1] + nodes["root"][3] // 2,
                    )
                for segment in routes[0]:
                    for rect in nodes.values():
                        self.assertFalse(
                            TestMarriageLayout._crosses(segment, rect)
                        )

    def test_single_partner_child_branch_starts_at_connector_center(self):
        people = {
            "root": FakePerson("root", ["family"]),
            "partner": FakePerson("partner"),
            "child1": FakePerson("child1"),
            "child2": FakePerson("child2"),
            "other-child": FakePerson("other-child"),
        }
        families = {
            "family": FakeFamily(
                "family", ["child1", "child2"], "root", "partner"
            )
        }
        sizes = {"root": (121, 61), "partner": (260, 84)}

        for spread in (False, True):
            if spread:
                people["root"] = FakePerson("root", ["family", "other"])
                families["other"] = FakeFamily(
                    "other", ["other-child"], "root"
                )
            tree = build_descendant_tree(FakeDb(people, families), "root", 2)
            assert tree is not None
            for direction in (
                "horizontal-right",
                "horizontal-left",
                "vertical-down",
                "vertical-up",
            ):
                with self.subTest(spread=spread, direction=direction):
                    nodes = layout_descendant_tree(
                        tree, direction, sizes, show_spouses=True
                    )
                    route = orthogonal_routes(tree, nodes, direction, True)[0]
                    dotted = partnership_routes(tree, nodes, direction)[0][0]
                    root = nodes["root"]
                    partner = nodes[partner_placement_key("root", "family")]
                    if direction.startswith("horizontal"):
                        expected_origin = (
                            dotted[0],
                            (root[1] + root[3] + partner[1]) // 2,
                        )
                    else:
                        expected_origin = (
                            (root[0] + root[2] + partner[0]) // 2,
                            dotted[1],
                        )
                    self.assertEqual(route[0][:2], expected_origin)


class TestMarriageLayout(unittest.TestCase):
    def setUp(self):
        people = {
            "root": FakePerson("root", ["f1", "f2", "f3"]),
            "partner1": FakePerson("partner1"),
            "partner2": FakePerson("partner2"),
            "partner3": FakePerson("partner3"),
            "child1": FakePerson("child1", ["child-family"]),
            "child2": FakePerson("child2"),
            "child3": FakePerson("child3"),
            "child-partner": FakePerson("child-partner"),
        }
        families = {
            "f1": FakeFamily("f1", ["child1", "child2"], "root", "partner1"),
            "f2": FakeFamily("f2", ["child3"], "root", "partner2"),
            "f3": FakeFamily("f3", [], "root", "partner3"),
            "child-family": FakeFamily(
                "child-family", [], "child1", "child-partner"
            ),
        }
        tree = build_descendant_tree(FakeDb(people, families), "root", 2)
        assert tree is not None
        self.tree = tree
        self.sizes = {
            "root": (161, 67),
            "partner1": (240, 98),
            "partner2": (181, 81),
            "child1": (130, 45),
            "child-partner": (190, 80),
        }
        self.marriage_sizes = {
            ("root", "f1"): (250, 140),
            ("root", "f2"): (365, 117),
            ("root", "f3"): (285, 128),
            ("child1", "child-family"): (320, 60),
        }
        self.directions = (
            "horizontal-right",
            "horizontal-left",
            "vertical-down",
            "vertical-up",
        )

    @staticmethod
    def _crosses(segment: Segment, rect: Rect) -> bool:
        x1, y1, x2, y2 = segment
        x, y, width, height = rect
        if x1 == x2:
            return x < x1 < x + width and max(y, min(y1, y2)) < min(
                y + height, max(y1, y2)
            )
        return y < y1 < y + height and max(x, min(x1, x2)) < min(
            x + width, max(x1, x2)
        )

    def test_dates_stay_near_partners_without_crossing_boxes_or_lines(self):
        for style, direction in product(range(3), self.directions):
            with self.subTest(style=style, direction=direction):
                nodes = layout_descendant_tree(
                    self.tree,
                    direction,
                    self.sizes,
                    True,
                    self.marriage_sizes,
                    tree_style=style,
                )
                labels = marriage_label_rects(
                    self.tree, nodes, direction, self.marriage_sizes
                )
                self.assertEqual(set(labels), set(self.marriage_sizes))
                dotted = partnership_routes(
                    self.tree, nodes, direction, labels
                )
                self.assertEqual(len(dotted), len(self.marriage_sizes))
                self.assertTrue(all(dotted))
                routes = dotted + orthogonal_routes(
                    self.tree, nodes, direction, True, labels
                )
                for key, rect in labels.items():
                    self.assertEqual(rect[2:], self.marriage_sizes[key])
                    self.assertGreaterEqual(rect[0], MARGIN)
                    self.assertGreaterEqual(rect[1], MARGIN)
                    for other in nodes.values():
                        self.assertFalse(
                            TestMeasuredLayout._overlap(rect, other)
                        )
                    for other_key, other in labels.items():
                        if key != other_key:
                            self.assertFalse(
                                TestMeasuredLayout._overlap(rect, other)
                            )
                    for route in routes:
                        for segment in route:
                            self.assertFalse(
                                self._crosses(segment, rect), (key, segment)
                            )

                axis = 1 if direction.startswith("horizontal") else 0
                for node in (self.tree, self.tree.children[0]):
                    parent = nodes[node.handle]
                    previous = parent
                    partners = [
                        family
                        for family in node.families
                        if partner_placement_key(node.handle, family.handle)
                        in nodes
                    ]
                    for index, family in enumerate(partners):
                        key = partner_placement_key(node.handle, family.handle)
                        partner = nodes[key]
                        label = labels[key]
                        if len(partners) > 1:
                            line = (
                                parent[1 - axis]
                                + parent[3 - axis] // 2
                                + PARTNER_LINE_OFFSET * (index + 1)
                            )
                            if direction.startswith("horizontal"):
                                if direction == "horizontal-right":
                                    self.assertEqual(
                                        label[0] + label[2],
                                        line - MARRIAGE_PADDING,
                                    )
                                else:
                                    self.assertEqual(
                                        label[0], line + MARRIAGE_PADDING
                                    )
                                self.assertEqual(
                                    label[1] + label[3],
                                    partner[1] - MARRIAGE_PADDING,
                                )
                            else:
                                self.assertEqual(
                                    label[0] + label[2],
                                    partner[0] - MARRIAGE_PADDING,
                                )
                                if direction == "vertical-down":
                                    self.assertEqual(
                                        label[1] + label[3],
                                        line - MARRIAGE_PADDING,
                                    )
                                else:
                                    self.assertEqual(
                                        label[1], line + MARRIAGE_PADDING
                                    )
                        else:
                            midpoint = (
                                previous[axis]
                                + previous[axis + 2]
                                + partner[axis]
                                - label[axis + 2]
                            ) // 2
                            self.assertEqual(label[axis], midpoint)
                            self.assertGreaterEqual(
                                label[axis],
                                previous[axis]
                                + previous[axis + 2]
                                + MARRIAGE_PADDING,
                            )
                            self.assertLessEqual(
                                label[axis] + label[axis + 2],
                                partner[axis] - MARRIAGE_PADDING,
                            )
                        previous = partner

    def test_multiple_partners_keep_compact_gaps_around_boxes_and_dates(self):
        for (style, base_gap), direction in product(
            ((0, 20), (1, 10), (2, 40)), self.directions
        ):
            with self.subTest(style=style, direction=direction):
                marriage_sizes = {("root", "f2"): (250, 40)}
                nodes = layout_descendant_tree(
                    self.tree,
                    direction,
                    self.sizes,
                    True,
                    marriage_sizes,
                    tree_style=style,
                )
                labels = marriage_label_rects(
                    self.tree, nodes, direction, marriage_sizes
                )
                axis = 1 if direction.startswith("horizontal") else 0
                previous_end = nodes["root"][axis] + nodes["root"][axis + 2]
                horizontal = direction.startswith("horizontal")
                for handle in ("f1", "f2", "f3"):
                    key = partner_placement_key("root", handle)
                    partner = nodes[key]
                    gap = partner[axis] - previous_end
                    label_extent = (
                        marriage_sizes[key][1 if horizontal else 0]
                        if key in marriage_sizes
                        else 0
                    )
                    minimum = (
                        max(base_gap, label_extent + 2 * MARRIAGE_PADDING)
                        if key in marriage_sizes
                        else base_gap
                    )
                    # partner2 moves along to be centered on its child.
                    if handle == "f2":
                        self.assertGreaterEqual(gap, minimum)
                    else:
                        self.assertEqual(gap, minimum)
                    if key in labels:
                        label = labels[key]
                        self.assertEqual(
                            label[axis] + label[axis + 2] + MARRIAGE_PADDING,
                            partner[axis],
                        )
                    previous_end = partner[axis] + partner[axis + 2]

    def test_style_child_routes_clear_boxes_without_marriage_labels(self):
        for style, direction in product(range(3), self.directions):
            with self.subTest(style=style, direction=direction):
                nodes = layout_descendant_tree(
                    self.tree, direction, self.sizes, True, tree_style=style
                )
                for route in orthogonal_routes(
                    self.tree, nodes, direction, True
                ):
                    for segment in route:
                        for rect in nodes.values():
                            self.assertFalse(self._crosses(segment, rect))

    def test_no_dates_or_hidden_spouses_preserve_existing_layout(self):
        for direction in self.directions:
            for show_spouses in (False, True):
                with self.subTest(direction=direction, spouses=show_spouses):
                    baseline = layout_descendant_tree(
                        self.tree, direction, self.sizes, show_spouses
                    )
                    nodes = layout_descendant_tree(
                        self.tree,
                        direction,
                        self.sizes,
                        show_spouses,
                        {} if show_spouses else self.marriage_sizes,
                    )
                    self.assertEqual(nodes, baseline)
                    self.assertEqual(
                        marriage_label_rects(
                            self.tree,
                            nodes,
                            direction,
                            {} if show_spouses else self.marriage_sizes,
                        ),
                        {},
                    )


class TestParentGeneration(unittest.TestCase):
    DIRECTIONS = (
        "horizontal-right",
        "horizontal-left",
        "vertical-down",
        "vertical-up",
    )

    @staticmethod
    def _scene(direction, show_spouses=True, tree_style=0):
        people = {
            "root": FakePerson("root", ["f1", "f2", "f3"], ["pr"]),
            "p1": FakePerson("p1", ["f1"], ["pp1"]),
            "p2": FakePerson("p2", ["f2"], ["pp2"]),
            "p3": FakePerson("p3", ["f3"], ["pp3"]),
            "child": FakePerson("child", [], ["f1"]),
        }
        families = {
            "f1": FakeFamily("f1", ["child"], "root", "p1"),
            "f2": FakeFamily("f2", [], "root", "p2"),
            "f3": FakeFamily("f3", [], "root", "p3"),
            "pr": FakeFamily("pr", ["root"], "rf", "rm"),
            "pp1": FakeFamily("pp1", ["p1"], "f1f", "f1m"),
            "pp2": FakeFamily("pp2", ["p2"], None, "f2m"),
            "pp3": FakeFamily("pp3", ["p3"], "f3f", "f3m"),
        }
        for handle in ("rf", "rm", "f1f", "f1m", "f2m", "f3f", "f3m"):
            people[handle] = FakePerson(handle)
        db = FakeDb(people, families)
        tree = build_descendant_tree(db, "root", 3)
        assert tree is not None
        sizes = {"rf": (200, 60), "f3m": (150, 40)}
        nodes = layout_descendant_tree(
            tree, direction, sizes, show_spouses, tree_style=tree_style
        )
        parents = build_parent_families(db, tree, show_spouses)
        return tree, nodes, parents, sizes

    @staticmethod
    def _overlap(first, second):
        ax, ay, aw, ah = first
        bx, by, bw, bh = second
        return ax < bx + bw and bx < ax + aw and ay < by + bh and by < ay + ah

    @staticmethod
    def _crosses(segment, rect):
        x1, y1, x2, y2 = segment
        x, y, width, height = rect
        if x1 == x2:
            low, high = sorted((y1, y2))
            return x < x1 < x + width and low < y + height and y < high
        low, high = sorted((x1, x2))
        return y < y1 < y + height and low < x + width and x < high

    def test_parents_precede_root_generation_in_all_directions(self):
        for style, direction in product(range(3), self.DIRECTIONS):
            with self.subTest(style=style, direction=direction):
                tree, nodes, parents, sizes = self._scene(
                    direction, tree_style=style
                )
                placed, dotted, routes = add_parent_generation(
                    tree, nodes, parents, direction, sizes, tree_style=style
                )
                horizontal = direction.startswith("horizontal")
                axis = 0 if horizontal else 1
                keys = [
                    parent_placement_key(family.handle, handle)
                    for family in parents
                    for handle in family.parent_handles
                ]
                self.assertEqual(len(keys), 7)
                self.assertEqual(len(placed), len(nodes) + 7)
                root = placed["root"]
                for key in keys:
                    rect = placed[key]
                    if direction in ("horizontal-right", "vertical-down"):
                        gap = root[axis] - rect[axis] - rect[axis + 2]
                    else:
                        gap = rect[axis] - root[axis] - root[axis + 2]
                    self.assertGreaterEqual(gap, LEVEL_GAP)

                rects = list(placed.values())
                self.assertGreaterEqual(min(r[0] for r in rects), MARGIN)
                self.assertGreaterEqual(min(r[1] for r in rects), MARGIN)
                for index, first in enumerate(rects):
                    for second in rects[index + 1 :]:
                        self.assertFalse(self._overlap(first, second))

                self.assertEqual(len(dotted), 3)
                self.assertEqual(len(routes), 4)
                for route in dotted + routes:
                    for x1, y1, x2, y2 in route:
                        self.assertTrue(x1 == x2 or y1 == y2)
                for route in routes:
                    for segment in route:
                        for rect in rects:
                            self.assertFalse(self._crosses(segment, rect))

    def test_each_child_branch_ends_at_its_child(self):
        tree, nodes, parents, sizes = self._scene("horizontal-right")
        placed, _dotted, routes = add_parent_generation(
            tree, nodes, parents, "horizontal-right", sizes
        )
        ends = {route[-1][2:] for route in routes}
        expected = {
            (placed[key][0], placed[key][1] + placed[key][3] // 2)
            for key in ["root"]
            + [
                partner_placement_key("root", family)
                for family in ("f1", "f2", "f3")
            ]
        }
        self.assertEqual(ends, expected)

    def test_single_parent_couple_is_centered_on_its_child(self):
        tree, nodes, parents, sizes = self._scene(
            "vertical-down", show_spouses=False
        )
        placed, dotted, routes = add_parent_generation(
            tree, nodes, parents, "vertical-down", sizes
        )
        father = placed[parent_placement_key("pr", "rf")]
        mother = placed[parent_placement_key("pr", "rm")]
        root = placed["root"]
        self.assertAlmostEqual(
            (father[0] + mother[0] + mother[2]) / 2,
            root[0] + root[2] / 2,
            delta=1,
        )
        self.assertEqual(mother[0] - father[0] - father[2], PARTNER_GAP)
        self.assertEqual(len(dotted), 1)
        self.assertEqual(len(routes), 1)

    def test_parent_gap_follows_style_with_simplified_sizes(self):
        for (style, gap), direction in product(
            ((0, 20), (1, 10), (2, 40)), self.DIRECTIONS
        ):
            with self.subTest(style=style, direction=direction):
                tree, nodes, parents, sizes = self._scene(
                    direction, show_spouses=False, tree_style=style
                )
                sizes[parent_placement_key("pr", "rf")] = (140, 35)
                sizes[parent_placement_key("pr", "rm")] = (140, 35)
                placed, _dotted, _routes = add_parent_generation(
                    tree, nodes, parents, direction, sizes, tree_style=style
                )
                father = placed[parent_placement_key("pr", "rf")]
                mother = placed[parent_placement_key("pr", "rm")]
                axis = 1 if direction.startswith("horizontal") else 0
                self.assertEqual(
                    mother[axis] - father[axis] - father[axis + 2], gap
                )
                self.assertEqual(father[2:], (140, 35))
                self.assertEqual(mother[2:], (140, 35))

    def test_without_parents_layout_is_unchanged(self):
        tree, nodes, _parents, sizes = self._scene("horizontal-right")
        self.assertEqual(
            add_parent_generation(tree, nodes, [], "horizontal-right", sizes),
            (nodes, [], []),
        )


class TestStyledLayout(unittest.TestCase):
    DIRECTIONS = TestParentGeneration.DIRECTIONS

    def test_sibling_partner_and_family_gaps_change_without_overlaps(self):
        people = {
            "root": FakePerson("root", ["f1", "f2"]),
            "a": FakePerson("a", ["pair"]),
            "b": FakePerson("b"),
            "c": FakePerson("c"),
            "d": FakePerson("d"),
            "partner": FakePerson("partner"),
        }
        families = {
            "f1": FakeFamily("f1", ["a", "b"], "root"),
            "f2": FakeFamily("f2", ["c", "d"], "root"),
            "pair": FakeFamily("pair", [], "a", "partner"),
        }
        tree = build_descendant_tree(FakeDb(people, families), "root", 3)
        for (style, gap), direction, spouses in product(
            ((0, 10), (1, 5), (2, 20)), self.DIRECTIONS, (False, True)
        ):
            with self.subTest(
                style=style, direction=direction, spouses=spouses
            ):
                nodes = layout_descendant_tree(
                    tree, direction, show_spouses=spouses, tree_style=style
                )
                axis = 1 if direction.startswith("horizontal") else 0

                def distance(first, second):
                    return (
                        nodes[second][axis]
                        - nodes[first][axis]
                        - nodes[first][axis + 2]
                    )

                self.assertEqual(distance("c", "d"), gap)
                if spouses:
                    key = partner_placement_key("a", "pair")
                    self.assertEqual(distance("a", key), 2 * gap)
                    self.assertEqual(distance(key, "b"), 2 * gap)
                    self.assertEqual(distance("b", "c"), 4 * gap)
                else:
                    self.assertEqual(distance("a", "b"), gap)
                    self.assertEqual(distance("b", "c"), gap)
                rects = list(nodes.values())
                for index, first in enumerate(rects):
                    for second in rects[index + 1 :]:
                        self.assertFalse(
                            TestMeasuredLayout._overlap(first, second)
                        )
                for route in orthogonal_routes(
                    tree, nodes, direction, spouses
                ):
                    for segment in route:
                        for rect in rects:
                            self.assertFalse(
                                TestMarriageLayout._crosses(segment, rect)
                            )

    def test_repeated_person_retains_each_occurrences_measured_size(self):
        people = {
            "root": FakePerson("root", ["family"]),
            "child": FakePerson("child", ["pair"]),
        }
        families = {
            "family": FakeFamily("family", ["child"], "root"),
            "pair": FakeFamily("pair", [], "child", "root"),
        }
        tree = build_descendant_tree(FakeDb(people, families), "root", 3)
        key = partner_placement_key("child", "pair")
        sizes = {"root": (300, 100), key: (120, 25)}
        for direction in self.DIRECTIONS:
            with self.subTest(direction=direction):
                nodes = layout_descendant_tree(
                    tree, direction, sizes, True, tree_style=1
                )
                self.assertEqual(nodes["root"][2:], (300, 100))
                self.assertEqual(nodes[key][2:], (120, 25))


if __name__ == "__main__":
    unittest.main()
