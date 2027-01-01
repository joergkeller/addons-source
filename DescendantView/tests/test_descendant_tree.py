# Copyright (C) 2026 Jörg Keller
#
# This program is free software; you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation; either version 2 of the License, or
# (at your option) any later version.
#

import unittest
import sys
import ast
import math
from html import escape
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

ADDON_DIR = str(Path(__file__).resolve().parent.parent)
if ADDON_DIR not in sys.path:
    sys.path.insert(0, ADDON_DIR)

from descendant_tree import (
    DescendantFamily,
    DescendantNode,
    build_descendant_tree,
    build_parent_families,
    collapse_descendants,
)
import descendant_layout
from tests.fakes import (
    FakeDb,
    FakeEvent,
    FakeEventRef,
    FakeFamily,
    FakePerson,
)


def load_method(filename, class_name, method_name, namespace=None):
    """Load GTK-dependent methods for focused tests without requiring GTK."""
    source = Path(ADDON_DIR, filename)
    cls = next(
        node
        for node in ast.parse(source.read_text(encoding="utf-8")).body
        if isinstance(node, ast.ClassDef) and node.name == class_name
    )
    method = next(
        node
        for node in cls.body
        if isinstance(node, ast.FunctionDef) and node.name == method_name
    )
    namespace = {} if namespace is None else namespace
    namespace.setdefault("math", math)
    exec(
        compile(
            ast.Module(body=[method], type_ignores=[]), str(source), "exec"
        ),
        namespace,
    )
    return namespace[method_name]


class TestGrampsCompatibility(unittest.TestCase):
    def test_compact_partner_default_applies_only_on_entry(self):
        style_callback = load_method(
            "DescendantView.py", "DescendantView", "cb_update_tree_style"
        )
        spouse_callback = load_method(
            "DescendantView.py", "DescendantView", "cb_update_show_spouses"
        )
        values = {"interface.descendantview-show-spouses": True}
        config = Mock()
        config.get.side_effect = values.__getitem__
        view = SimpleNamespace(
            tree_style=0,
            show_spouses=True,
            _config=config,
            get_active=lambda: "root",
            goto_handle=Mock(),
        )
        redraw_styles = []
        view.goto_handle.side_effect = lambda _handle: redraw_styles.append(
            view.tree_style
        )

        def notify(key, value):
            values[key] = value
            spouse_callback(view, config, 0, value, None)

        config.set.side_effect = notify
        style_callback(view, config, 0, 1, None)
        self.assertEqual(view.tree_style, 1)
        self.assertFalse(view.show_spouses)
        config.set.assert_called_once_with(
            "interface.descendantview-show-spouses", False
        )
        view.goto_handle.assert_called_once_with("root")
        self.assertEqual(redraw_styles, [1])

        config.set("interface.descendantview-show-spouses", True)
        self.assertTrue(view.show_spouses)
        config.set.reset_mock()
        for style in (1, 2, 0):
            with self.subTest(style=style):
                view.goto_handle.reset_mock()
                style_callback(view, config, 0, style, None)
                self.assertEqual(view.tree_style, style)
                self.assertTrue(view.show_spouses)
                config.set.assert_not_called()
                view.goto_handle.assert_called_once_with("root")

        style_callback(view, config, 0, 1, None)
        self.assertFalse(view.show_spouses)
        config.set.reset_mock()
        style_callback(view, config, 0, 0, None)
        self.assertFalse(view.show_spouses)
        style_callback(view, config, 0, 1, None)
        config.set.assert_not_called()
        self.assertFalse(view.show_spouses)

    def test_new_view_preserves_saved_compact_partner_override(self):
        source = Path(ADDON_DIR, "DescendantView.py")
        cls = next(
            node
            for node in ast.parse(source.read_text(encoding="utf-8")).body
            if isinstance(node, ast.ClassDef) and node.name == "DescendantView"
        )
        cls.body = [
            node
            for node in cls.body
            if (
                isinstance(node, ast.Assign)
                and any(
                    isinstance(target, ast.Name)
                    and target.id == "CONFIGSETTINGS"
                    for target in node.targets
                )
            )
            or (isinstance(node, ast.FunctionDef) and node.name == "__init__")
        ]
        config = Mock()

        class NavigationView:
            def __init__(self, *_args):
                self._config = config
                self.additional_uis = []
                self.additional_ui = []

        namespace = {
            "NavigationView": NavigationView,
            "PersonBookmarks": object,
            "FormattingHelper": Mock(),
            "PersonMenu": Mock(),
            "PersonBoxFactory": Mock(),
            "_": lambda text: text,
        }
        exec(
            compile(
                ast.Module(body=[cls], type_ignores=[]), str(source), "exec"
            ),
            namespace,
        )
        view_class = namespace["DescendantView"]
        values = dict(view_class.CONFIGSETTINGS)
        values["interface.descendantview-tree-style"] = 1
        values["interface.descendantview-show-spouses"] = True
        values["interface.descendantview-show-only-male-descendants"] = True
        config.get.side_effect = values.__getitem__
        view_class.person_rebuild = Mock()
        view_class.change_db = Mock()
        view = view_class(Mock(), Mock(), Mock())
        self.assertEqual(view.tree_style, 1)
        self.assertTrue(view.show_spouses)
        self.assertTrue(view.show_only_male_descendants)
        config.set.assert_not_called()

    def test_style_setting_is_connected_to_redraw_callback(self):
        connect = load_method(
            "DescendantView.py", "DescendantView", "config_connect"
        )
        view = Mock()
        connect(view)
        view._config.connect.assert_any_call(
            "interface.descendantview-tree-style", view.cb_update_tree_style
        )
        view._config.connect.assert_any_call(
            "interface.descendantview-show-only-male-descendants",
            view.cb_update_show_only_male_descendants,
        )

    def test_database_signals_include_media_and_tags(self):
        connect = load_method(
            "DescendantView.py", "DescendantView", "_connect_db_signals"
        )
        signals = []
        view = SimpleNamespace(
            person_rebuild=Mock(),
            _add_db_signal=lambda name, handler: signals.append(
                (name, handler)
            ),
        )

        connect(view)

        registered = {name for name, _callback in signals}
        self.assertTrue(
            {
                "media-add",
                "media-update",
                "media-delete",
                "media-rebuild",
                "tag-add",
                "tag-update",
                "tag-delete",
                "tag-rebuild",
                "family-rebuild",
                "event-rebuild",
            }.issubset(registered)
        )
        for _name, callback in signals:
            self.assertIs(callback, view.person_rebuild)

    def test_database_switch_clears_formatting_cache_before_rebuild(self):
        change_db = load_method(
            "DescendantView.py", "DescendantView", "change_db"
        )
        calls = []
        helper = SimpleNamespace(
            clear_cache=lambda: calls.append("clear_cache"),
            reload_symbols=lambda: calls.append("reload_symbols"),
        )
        view = SimpleNamespace(
            format_helper=helper,
            active=True,
            _change_db=lambda _database: calls.append("change_db"),
            build_tree=lambda: calls.append("build_tree"),
        )
        db = Mock()

        change_db(view, db)

        self.assertEqual(
            calls,
            ["change_db", "clear_cache", "reload_symbols", "build_tree"],
        )

    def test_display_callbacks_use_stored_booleans_and_keep_same_root(self):
        for attribute, key in (
            (
                "show_images",
                "interface.descendantview-show-images",
            ),
            (
                "show_tags",
                "interface.descendantview-show-tags",
            ),
            (
                "show_spouses",
                "interface.descendantview-show-spouses",
            ),
            (
                "sort_children_partner",
                "interface.descendantview-sort-children-partner",
            ),
            (
                "show_marriage_data",
                "interface.descendantview-show-marriage-data",
            ),
            (
                "show_parents",
                "interface.descendantview-show-parents",
            ),
            (
                "show_only_male_descendants",
                "interface.descendantview-show-only-male-descendants",
            ),
        ):
            with self.subTest(attribute=attribute):
                callback = load_method(
                    "DescendantView.py",
                    "DescendantView",
                    f"cb_update_{attribute}",
                )
                config = Mock()
                view = SimpleNamespace(
                    _config=config,
                    box_factory=SimpleNamespace(
                        show_images=None, show_tags=None
                    ),
                    show_spouses=True,
                    sort_children_partner=True,
                    show_marriage_data=True,
                    scrolledwindow=Mock(),
                    get_active=lambda: "root",
                    goto_handle=Mock(),
                )
                target = (
                    view.box_factory
                    if attribute in ("show_images", "show_tags")
                    else view
                )
                for enabled in (False, True, False):
                    config.get.return_value = enabled
                    callback(view, config, 0, str(enabled), None)
                    self.assertIs(getattr(target, attribute), enabled)
                    config.get.assert_called_with(key)
                    view.goto_handle.assert_called_with("root")
                self.assertEqual(view.goto_handle.call_count, 3)
                view.scrolledwindow.get_hadjustment().set_value.assert_not_called()
                view.scrolledwindow.get_vadjustment().set_value.assert_not_called()

    def test_marriage_option_is_a_checkbox(self):
        gtk = SimpleNamespace(Grid=Mock())
        panel = load_method(
            "DescendantView.py",
            "DescendantView",
            "config_panel",
            {"Gtk": gtk, "_": lambda text: text},
        )
        dialog = Mock()
        panel(SimpleNamespace(_config=Mock()), dialog)
        dialog.add_checkbox.assert_any_call(
            gtk.Grid.return_value,
            "Show marriage data",
            4,
            "interface.descendantview-show-marriage-data",
        )
        dialog.add_checkbox.assert_any_call(
            gtk.Grid.return_value,
            "Show partner",
            2,
            "interface.descendantview-show-spouses",
        )
        dialog.add_checkbox.assert_any_call(
            gtk.Grid.return_value,
            "Sort children/partner",
            3,
            "interface.descendantview-sort-children-partner",
        )
        dialog.add_checkbox.assert_any_call(
            gtk.Grid.return_value,
            "Show only male descendants",
            6,
            "interface.descendantview-show-only-male-descendants",
            tooltip=(
                "Hide female descendants and their branches. Descendants "
                "with unknown or other gender remain visible."
            ),
        )
        dialog.add_combo.assert_any_call(
            gtk.Grid.return_value,
            "Tree style",
            7,
            "interface.descendantview-tree-style",
            ((0, "Standard"), (1, "Compact"), (2, "Expanded")),
        )
        dialog.add_combo.assert_any_call(
            gtk.Grid.return_value,
            "Tree direction",
            8,
            "interface.descendantview-tree-direction",
            (
                (0, "Vertical (↓)"),
                (1, "Vertical (↑)"),
                (2, "Horizontal (→)"),
                (3, "Horizontal (←)"),
            ),
        )
        dialog.add_slider.assert_any_call(
            gtk.Grid.return_value,
            "Tree depth",
            12,
            "interface.descendantview-tree-depth",
            (2, 12),
        )
        source = Path(ADDON_DIR, "DescendantView.py").read_text(
            encoding="utf-8"
        )
        view_class = next(
            node
            for node in ast.parse(source).body
            if isinstance(node, ast.ClassDef) and node.name == "DescendantView"
        )
        settings = ast.literal_eval(
            next(
                node.value
                for node in view_class.body
                if isinstance(node, ast.Assign)
                and any(
                    isinstance(target, ast.Name)
                    and target.id == "CONFIGSETTINGS"
                    for target in node.targets
                )
            )
        )
        self.assertIn(
            ("interface.descendantview-sort-children-partner", False),
            settings,
        )
        self.assertIn(("interface.descendantview-tree-style", 0), settings)
        self.assertIn(
            ("interface.descendantview-show-only-male-descendants", False),
            settings,
        )

    def test_partner_checkbox_tracks_config_and_disconnects_when_closed(self):
        panel = load_method(
            "DescendantView.py",
            "DescendantView",
            "config_panel",
            {"Gtk": SimpleNamespace(Grid=Mock()), "_": lambda text: text},
        )
        config = Mock()
        config.connect.return_value = 42
        dialog = Mock()
        panel(SimpleNamespace(_config=config), dialog)
        checkbox = dialog.add_checkbox.return_value
        notify = config.connect.call_args.args[1]
        for enabled in (False, True):
            config.get.return_value = enabled
            notify(config, 42, enabled, None)
            checkbox.set_active.assert_called_with(enabled)
        signal, destroy = checkbox.connect.call_args.args
        self.assertEqual(signal, "destroy")
        destroy(checkbox)
        config.disconnect.assert_called_once_with(42)

    def test_navigation_and_direction_changes_scroll_to_root(self):
        goto_handle = load_method(
            "DescendantView.py",
            "DescendantView",
            "goto_handle",
            {
                "build_descendant_tree": Mock(return_value="tree"),
                "build_parent_families": Mock(return_value=["parents"]),
                "collapse_descendants": lambda tree, _handles: tree,
                "direction_name": lambda _value: "horizontal-right",
            },
        )
        canvas = SimpleNamespace(set_scene=Mock())
        view = SimpleNamespace(
            dirty=True,
            active=True,
            canvas=canvas,
            _collapsed_descendants=set(),
            _tree_root_handle=None,
            dbstate=SimpleNamespace(db=Mock()),
            tree_depth=3,
            tree_direction=2,
            tree_style=0,
            show_spouses=True,
            sort_children_partner=True,
            show_only_male_descendants=True,
            show_marriage_data=True,
            show_parents=True,
            _update_output_actions=Mock(),
            uistate=SimpleNamespace(modify_statusbar=Mock()),
        )

        goto_handle(view, "root")

        build_tree_mock = goto_handle.__globals__["build_descendant_tree"]
        build_tree_mock.assert_called_once_with(
            view.dbstate.db, "root", 3, True, True
        )
        canvas.set_scene.assert_called_once_with(
            "tree",
            "horizontal-right",
            True,
            True,
            True,
            ["parents"],
            tree_style=0,
        )

        view.show_parents = False
        canvas.set_scene.reset_mock()
        goto_handle(view, "root")
        canvas.set_scene.assert_called_once_with(
            "tree",
            "horizontal-right",
            True,
            True,
            True,
            [],
            tree_style=0,
        )

        direction_callback = load_method(
            "DescendantView.py",
            "DescendantView",
            "cb_update_tree_direction",
        )
        view.get_active = Mock(return_value="root")
        view.goto_handle = Mock()
        direction_callback(view, None, 0, "3", None)
        view.goto_handle.assert_called_once_with("root")

    def test_database_redraw_preserves_scroll_position(self):
        build_tree = load_method(
            "DescendantView.py", "DescendantView", "build_tree"
        )
        view = SimpleNamespace(
            get_active=Mock(return_value="root"),
            goto_handle=Mock(),
        )

        build_tree(view)

        view.goto_handle.assert_called_once_with("root", scroll_to_root=False)

    def test_registration_targets_gramps_60(self):
        registration = (
            Path(__file__).resolve().parent.parent / "DescendantView.gpr.py"
        ).read_text(encoding="utf-8")

        self.assertIn('gramps_target_version="6.0"', registration)
        self.assertNotIn('gramps_target_version="6.1"', registration)


class TestDescendantTraversal(unittest.TestCase):
    def setUp(self):
        people = {
            "root": FakePerson("root", ["family1"]),
            "child1": FakePerson("child1", ["family2"]),
            "grand1": FakePerson("grand1", ["family3"]),
            "child2": FakePerson("child2"),
            "great1": FakePerson("great1"),
        }
        families = {
            "family1": FakeFamily("family1", ["child1", "child2", "child1"]),
            "family2": FakeFamily("family2", ["grand1"]),
            "family3": FakeFamily("family3", ["great1"]),
        }
        self.db = FakeDb(people, families)

    def test_builds_descendants_and_deduplicates_children(self):
        tree = build_descendant_tree(self.db, "root", 3)

        self.assertEqual(tree.handle, "root")
        self.assertEqual(
            [child.handle for child in tree.children],
            ["child1", "child2"],
        )
        self.assertEqual(tree.children[0].children[0].handle, "grand1")

    def test_collapsed_branch_uses_clickable_marker_without_mutating_tree(self):
        tree = build_descendant_tree(self.db, "root", 4)

        collapsed = collapse_descendants(tree, {"child1"})

        marker = collapsed.children[0].children[0]
        self.assertEqual(marker.handle, ("collapsed", "child1"))
        self.assertEqual(marker.collapse_marker_for, "child1")
        self.assertEqual(marker.collapsed_count, 2)
        self.assertEqual(collapsed.children[1].handle, "child2")
        self.assertEqual(
            tree.children[0].children[0].children[0].handle, "great1"
        )
        for show_spouses in (False, True):
            with self.subTest(show_spouses=show_spouses):
                nodes = descendant_layout.layout_descendant_tree(
                    collapsed,
                    "horizontal-right",
                    {marker.handle: (22, 22)},
                    show_spouses=show_spouses,
                )
                self.assertIn(marker.handle, nodes)
                self.assertTrue(
                    descendant_layout.orthogonal_routes(
                        collapsed,
                        nodes,
                        "horizontal-right",
                        show_spouses=show_spouses,
                    )
                )

    def test_counts_respect_depth_and_nested_collapses(self):
        tree = build_descendant_tree(self.db, "root", 4)
        collapsed = collapse_descendants(tree, {"root", "child1"})
        self.assertEqual(collapsed.children[0].collapsed_count, 4)

        expanded_root = collapse_descendants(tree, {"child1"})
        self.assertEqual(expanded_root.children[0].children[0].collapsed_count, 2)
        shallow = build_descendant_tree(self.db, "root", 2)
        self.assertEqual(
            collapse_descendants(shallow, {"root"}).children[0].collapsed_count,
            2,
        )

    def test_collapse_toggle_rebuilds_same_root_and_expands_again(self):
        tree = build_descendant_tree(self.db, "root", 4)
        is_collapsed = load_method(
            "DescendantView.py",
            "DescendantView",
            "is_descendants_collapsed",
        )
        has_descendants = load_method(
            "DescendantView.py",
            "DescendantView",
            "has_displayed_descendants",
        )
        toggle = load_method(
            "DescendantView.py", "DescendantView", "toggle_descendants"
        )
        view = SimpleNamespace(
            _collapsed_descendants=set(),
            canvas=SimpleNamespace(tree=tree),
            get_active=Mock(return_value="root"),
            goto_handle=Mock(),
        )
        view.is_descendants_collapsed = lambda handle: is_collapsed(
            view, handle
        )
        view.has_displayed_descendants = lambda handle: has_descendants(
            view, handle
        )

        toggle(view, "child1")

        self.assertEqual(view._collapsed_descendants, {"child1"})
        view.goto_handle.assert_called_once_with("root", scroll_to_root=False)
        view.canvas.tree = collapse_descendants(
            tree, view._collapsed_descendants
        )
        toggle(view, "child1")
        self.assertEqual(view._collapsed_descendants, set())
        self.assertEqual(view.goto_handle.call_count, 2)

    def test_gender_filter_prunes_female_branches_but_preserves_relatives(self):
        people = {
            "root": FakePerson(
                "root", ["family"], ["parents"], gender=FakePerson.FEMALE
            ),
            "partner": FakePerson("partner", gender=FakePerson.FEMALE),
            "parent": FakePerson("parent", gender=FakePerson.FEMALE),
            "son": FakePerson("son", ["son-family"], gender=FakePerson.MALE),
            "son-partner": FakePerson(
                "son-partner", gender=FakePerson.FEMALE
            ),
            "daughter": FakePerson(
                "daughter", ["daughter-family"], gender=FakePerson.FEMALE
            ),
            "unknown": FakePerson(
                "unknown", ["unknown-family"], gender=FakePerson.UNKNOWN
            ),
            "other": FakePerson("other", gender=FakePerson.OTHER),
            "grandson": FakePerson("grandson", gender=FakePerson.MALE),
            "hidden-grandson": FakePerson(
                "hidden-grandson", gender=FakePerson.MALE
            ),
            "unknown-grandson": FakePerson(
                "unknown-grandson", gender=FakePerson.MALE
            ),
        }
        families = {
            "family": FakeFamily(
                "family",
                ["son", "daughter", "unknown", "other"],
                father="partner",
                mother="root",
            ),
            "parents": FakeFamily("parents", ["root"], mother="parent"),
            "son-family": FakeFamily(
                "son-family",
                ["grandson"],
                father="son",
                mother="son-partner",
            ),
            "daughter-family": FakeFamily(
                "daughter-family", ["hidden-grandson"], mother="daughter"
            ),
            "unknown-family": FakeFamily(
                "unknown-family", ["unknown-grandson"], father="unknown"
            ),
        }
        db = FakeDb(people, families)

        for sort in (False, True):
            with self.subTest(sort=sort):
                tree = build_descendant_tree(db, "root", 3, sort, True)
                self.assertEqual(tree.handle, "root")
                self.assertEqual(tree.families[0].partner_handle, "partner")
                self.assertEqual(
                    [child.handle for child in tree.children],
                    ["son", "unknown", "other"],
                )
                self.assertEqual(
                    tree.children[0].children[0].handle, "grandson"
                )
                self.assertEqual(
                    tree.children[0].families[0].partner_handle, "son-partner"
                )
                self.assertEqual(
                    tree.children[1].children[0].handle, "unknown-grandson"
                )
                parents = build_parent_families(db, tree, True)
                self.assertEqual(parents[0].parent_handles, ["parent"])

        unfiltered = build_descendant_tree(db, "root", 3)
        self.assertEqual(
            [child.handle for child in unfiltered.children],
            ["son", "daughter", "unknown", "other"],
        )
        self.assertEqual(
            unfiltered.children[1].children[0].handle, "hidden-grandson"
        )

    def test_sorting_orders_dated_slots_and_preserves_undated_positions(self):
        birth_events = {
            "birth-late": FakeEvent(30),
            "birth-early": FakeEvent(10),
            "birth-sibling-late": FakeEvent(30),
            "birth-sibling-early": FakeEvent(10),
        }
        birth_refs = {
            "late-child": FakeEventRef("birth-late"),
            "early-child": FakeEventRef("birth-early"),
            "sibling-late": FakeEventRef("birth-sibling-late"),
            "sibling-early": FakeEventRef("birth-sibling-early"),
        }
        people = {
            "root": FakePerson(
                "root",
                [
                    "late",
                    "undated-first",
                    "early",
                    "undated-last",
                    "siblings",
                ],
            ),
            "late-child": FakePerson(
                "late-child", birth_ref=birth_refs["late-child"]
            ),
            "undated-first-child": FakePerson("undated-first-child"),
            "early-child": FakePerson(
                "early-child", birth_ref=birth_refs["early-child"]
            ),
            "undated-last-child": FakePerson("undated-last-child"),
            "sibling-late": FakePerson(
                "sibling-late", birth_ref=birth_refs["sibling-late"]
            ),
            "sibling-undated": FakePerson("sibling-undated"),
            "sibling-early": FakePerson(
                "sibling-early", birth_ref=birth_refs["sibling-early"]
            ),
        }
        families = {
            "late": FakeFamily(
                "late",
                ["late-child"],
                event_refs=[FakeEventRef("marriage-late")],
            ),
            "undated-first": FakeFamily(
                "undated-first",
                ["undated-first-child"],
                event_refs=[FakeEventRef("fallback-marriage")],
            ),
            "early": FakeFamily(
                "early",
                ["early-child"],
                event_refs=[FakeEventRef("marriage-early")],
            ),
            "undated-last": FakeFamily("undated-last", ["undated-last-child"]),
            "siblings": FakeFamily(
                "siblings",
                ["sibling-late", "sibling-undated", "sibling-early"],
            ),
        }
        db = FakeDb(
            people,
            families,
            {
                **birth_events,
                "marriage-late": FakeEvent(30, is_marriage=True),
                "marriage-early": FakeEvent(10, is_marriage=True),
                "fallback-marriage": FakeEvent(1),
            },
        )

        unsorted = build_descendant_tree(db, "root", 2)
        sorted_tree = build_descendant_tree(db, "root", 2, True)

        self.assertEqual(
            [family.handle for family in unsorted.families],
            [
                "late",
                "undated-first",
                "early",
                "undated-last",
                "siblings",
            ],
        )
        self.assertEqual(
            [family.handle for family in sorted_tree.families],
            [
                "early",
                "undated-first",
                "late",
                "undated-last",
                "siblings",
            ],
        )
        self.assertEqual(
            [child.handle for child in sorted_tree.children],
            [
                "early-child",
                "undated-first-child",
                "late-child",
                "undated-last-child",
                "sibling-early",
                "sibling-undated",
                "sibling-late",
            ],
        )

    def test_deduplicates_descendants_across_different_families(self):
        people = {
            "root": FakePerson("root", ["root-family"]),
            "parent1": FakePerson("parent1", ["family1"]),
            "parent2": FakePerson("parent2", ["family2"]),
            "shared": FakePerson("shared"),
        }
        families = {
            "root-family": FakeFamily("root-family", ["parent1", "parent2"]),
            "family1": FakeFamily("family1", ["shared"]),
            "family2": FakeFamily("family2", ["shared"]),
        }
        db = FakeDb(people, families)

        tree = build_descendant_tree(db, "root", 3)

        self.assertEqual(
            [
                (
                    child.handle,
                    [grandchild.handle for grandchild in child.children],
                )
                for child in tree.children
            ],
            [("parent1", ["shared"]), ("parent2", [])],
        )

    def test_missing_root_returns_none(self):
        self.assertIsNone(build_descendant_tree(self.db, "missing", 3))

    def test_depth_limit_is_applied(self):
        tree = build_descendant_tree(self.db, "root", 2)

        self.assertEqual(
            [child.handle for child in tree.children],
            ["child1", "child2"],
        )
        self.assertEqual(tree.children[0].children, [])

    def test_relationship_cycle_is_terminated(self):
        people = {
            "one": FakePerson("one", ["family1"]),
            "two": FakePerson("two", ["family2"]),
        }
        families = {
            "family1": FakeFamily("family1", ["two"]),
            "family2": FakeFamily("family2", ["one"]),
        }
        db = FakeDb(people, families)

        tree = build_descendant_tree(db, "one", 8)

        self.assertEqual(tree.handle, "one")
        self.assertEqual(tree.children[0].handle, "two")
        self.assertEqual(tree.children[0].children, [])

    def test_families_keep_their_partners_and_children(self):
        people = {
            "root": FakePerson("root", ["family1", "family2", "childless"]),
            "child1": FakePerson("child1"),
            "child2": FakePerson("child2"),
            "partner1": FakePerson("partner1", ["partner-family"]),
            "partner2": FakePerson("partner2"),
            "partner3": FakePerson("partner3"),
            "stepchild": FakePerson("stepchild"),
        }
        families = {
            "family1": FakeFamily("family1", ["child1"], "root", "partner1"),
            "family2": FakeFamily("family2", ["child2"], "root", "partner2"),
            "childless": FakeFamily("childless", [], "root", "partner3"),
            "partner-family": FakeFamily(
                "partner-family", ["stepchild"], "partner1", "other-partner"
            ),
        }
        db = FakeDb(people, families)

        tree = build_descendant_tree(db, "root", 3)

        self.assertEqual(
            [
                (
                    family.partner_handle,
                    [child.handle for child in family.children],
                )
                for family in tree.families
            ],
            [
                ("partner1", ["child1"]),
                ("partner2", ["child2"]),
                ("partner3", []),
            ],
        )

    def test_childless_partners_are_included_at_the_depth_limit(self):
        people = {
            "root": FakePerson("root", ["family"]),
            "child": FakePerson("child", ["childless"]),
            "partner": FakePerson("partner"),
        }
        families = {
            "family": FakeFamily("family", ["child"], "root"),
            "childless": FakeFamily("childless", [], "child", "partner"),
        }
        db = FakeDb(people, families)

        tree = build_descendant_tree(db, "root", 2)

        self.assertEqual(
            tree.children[0].families[0].partner_handle, "partner"
        )

    def test_partners_are_included_at_the_depth_limit(self):
        people = {
            "root": FakePerson("root", ["family"]),
            "child": FakePerson("child", ["child-family"]),
            "partner": FakePerson("partner"),
            "grandchild": FakePerson("grandchild"),
        }
        families = {
            "family": FakeFamily("family", ["child"], "root", "root-partner"),
            "child-family": FakeFamily(
                "child-family", ["grandchild"], "child", "partner"
            ),
        }
        people["root-partner"] = FakePerson("root-partner")
        db = FakeDb(people, families)

        tree = build_descendant_tree(db, "root", 2)

        self.assertEqual(
            tree.children[0].families[0].partner_handle, "partner"
        )


class TestCollapseRendering(unittest.TestCase):
    def test_count_labels_are_measured_in_all_directions_and_styles(self):
        namespace = dict(vars(descendant_layout))
        namespace["Gtk"] = SimpleNamespace(
            StateFlags=SimpleNamespace(NORMAL=0)
        )
        textlayout = Mock()
        textlayout.get_pixel_size.side_effect = lambda: (
            9 * len(textlayout.set_text.call_args.args[0]), 18
        )
        namespace["PangoCairo"] = SimpleNamespace(
            create_layout=Mock(return_value=textlayout)
        )
        prepare = load_method(
            "descendant_canvas.py", "DescendantCanvas", "_prepare", namespace
        )
        set_scene = load_method(
            "descendant_canvas.py", "DescendantCanvas", "set_scene"
        )
        for count in (25, 1000):
            tree = DescendantNode(
                "root",
                [
                    DescendantFamily(
                        "family",
                        "partner",
                        [
                            DescendantNode("child%d" % index)
                            for index in range(count)
                        ],
                    )
                ],
            )
            collapsed = collapse_descendants(tree, {"root"})
            factory = Mock()
            factory.create.return_value = SimpleNamespace(size=(180, 60))
            canvas = SimpleNamespace(
                box_factory=factory,
                _clicks=Mock(),
                set_size_request=Mock(),
                queue_draw=Mock(),
                get_style_context=Mock(),
            )
            for direction in descendant_layout.DIRECTIONS.values():
                for style in (0, 1, 2):
                    for spouses in (False, True):
                        with self.subTest(
                            count=count,
                            direction=direction,
                            style=style,
                            spouses=spouses,
                        ):
                            factory.create.reset_mock()
                            set_scene(
                                canvas,
                                collapsed,
                                direction,
                                show_spouses=spouses,
                                show_marriage_data=False,
                                tree_style=style,
                            )
                            prepare(canvas, Mock())
                            textlayout.set_text.assert_called_with(
                                "+%d" % count, -1
                            )
                            marker = ("collapsed", "root")
                            self.assertEqual(
                                canvas.nodes[marker][2:],
                                (9 * len("+%d" % count) + 12, 26),
                            )
                            self.assertEqual(
                                canvas.collapse_markers, {marker: "root"}
                            )
                            self.assertEqual(
                                factory.create.call_count, 2 if spouses else 1
                            )
                            self.assertEqual(len(canvas.routes), 1)
                            self.assertEqual(len(canvas.routes[0]), 3)

    def test_marker_does_not_stroke_previous_partner_text_position(self):
        try:
            import cairo
        except ImportError as error:
            self.skipTest("Cairo is unavailable: %s" % error)
        pango = Mock()
        draw = load_method(
            "descendant_canvas.py",
            "DescendantCanvas",
            "_draw_collapse_marker",
            {"PangoCairo": pango},
        )
        surface = cairo.RecordingSurface(cairo.CONTENT_COLOR_ALPHA, None)
        context = cairo.Context(surface)
        context.set_line_width(2)
        context.move_to(10, 10)
        textlayout = SimpleNamespace(get_pixel_size=lambda: (30, 16))

        draw(context, (100, 100, 50, 24), textlayout)

        x, y, width, height = surface.ink_extents()
        self.assertGreaterEqual(x, 100)
        self.assertGreaterEqual(y, 100)
        self.assertLessEqual(x + width, 150)
        self.assertLessEqual(y + height, 124)
        self.assertEqual(list(context.copy_path()), [])
        self.assertEqual(context.get_line_width(), 2)
        pango.show_layout.assert_called_once_with(context, textlayout)
        image = cairo.ImageSurface(cairo.FORMAT_ARGB32, 160, 140)
        image_context = cairo.Context(image)
        image_context.set_source_surface(surface)
        image_context.paint()
        image.flush()
        pixels = image.get_data()
        stride = image.get_stride()

        def alpha_at(x, y):
            offset = y * stride + x * 4
            pixel = int.from_bytes(pixels[offset:offset + 4], sys.byteorder)
            return pixel >> 24

        self.assertEqual(alpha_at(102, 102), 0)
        self.assertEqual(alpha_at(125, 112), 255)

    def test_count_marker_click_expands_without_person_navigation(self):
        from hit_testing import PersonClickTracker, person_at

        marker = ("collapsed", "root")
        canvas = SimpleNamespace(
            nodes={marker: (100, 100, 50, 24)},
            collapse_markers={marker: "root"},
            placement_handles={},
            _clicks=PersonClickTracker(),
            on_person_clicked=Mock(),
            on_person_menu=Mock(),
            on_collapse_clicked=Mock(),
        )
        namespace = {
            "person_at": person_at,
            "Gdk": SimpleNamespace(
                EventType=SimpleNamespace(BUTTON_PRESS=1)
            ),
            "is_right_click": lambda event: event.button == 3,
        }
        press = load_method(
            "descendant_canvas.py", "DescendantCanvas",
            "cb_button_press", namespace,
        )
        release = load_method(
            "descendant_canvas.py", "DescendantCanvas",
            "cb_button_release", namespace,
        )
        event = SimpleNamespace(type=1, button=1, x=120, y=112)
        press(canvas, None, event)
        self.assertTrue(release(canvas, None, event))
        canvas.on_collapse_clicked.assert_called_once_with("root")
        canvas.on_person_clicked.assert_not_called()

        event.button = 3
        self.assertFalse(press(canvas, None, event))
        canvas.on_person_menu.assert_not_called()


class TestMarriageDisplay(unittest.TestCase):
    def test_canvas_detail_profiles_follow_root_depth_for_people_and_partners(
        self,
    ):
        people = {
            f"person-{depth}": FakePerson(
                f"person-{depth}", [f"family-{depth}"]
            )
            for depth in range(8)
        }
        people.update(
            {
                f"partner-{depth}": FakePerson(f"partner-{depth}")
                for depth in range(8)
            }
        )
        families = {
            f"family-{depth}": FakeFamily(
                f"family-{depth}",
                [f"person-{depth + 1}"] if depth < 7 else [],
                f"person-{depth}",
                f"partner-{depth}",
            )
            for depth in range(8)
        }
        db = FakeDb(people, families)
        namespace = dict(vars(descendant_layout))
        namespace["Gtk"] = SimpleNamespace(
            StateFlags=SimpleNamespace(NORMAL=0)
        )
        prepare = load_method(
            "descendant_canvas.py", "DescendantCanvas", "_prepare", namespace
        )
        set_scene = load_method(
            "descendant_canvas.py", "DescendantCanvas", "set_scene"
        )
        factory = Mock()
        factory.create.side_effect = lambda _context, _font, _handle, maxlines, **_options: SimpleNamespace(
            size=(140, 15 * maxlines + 11)
        )
        factory.create_marriage_date.return_value = SimpleNamespace(
            get_pixel_size=lambda: (90, 15)
        )
        canvas = SimpleNamespace(
            box_factory=factory,
            _clicks=Mock(),
            set_size_request=Mock(),
            queue_draw=Mock(),
            get_style_context=Mock(),
        )
        profiles = {
            0: [3] * 8,
            1: [3, 3, 3, 2, 1, 1, 1, 1],
            2: [5] * 8,
        }
        for tree_depth in (2, 3, 4, 5, 8):
            tree = build_descendant_tree(db, "person-0", tree_depth)
            for style, details in profiles.items():
                for direction in descendant_layout.DIRECTIONS.values():
                    with self.subTest(
                        tree_depth=tree_depth, style=style, direction=direction
                    ):
                        factory.create.reset_mock()
                        context = Mock()
                        set_scene(canvas, tree, direction, tree_style=style)
                        prepare(canvas, context)
                        self.assertEqual(len(canvas.nodes), 2 * tree_depth)
                        self.assertEqual(
                            len(canvas.marriage_labels), tree_depth
                        )
                        for depth, lines in enumerate(details[:tree_depth]):
                            for handle in (
                                f"person-{depth}",
                                f"partner-{depth}",
                            ):
                                factory.create.assert_any_call(
                                    context,
                                    canvas.get_style_context.return_value.get_font.return_value,
                                    handle,
                                    maxlines=lines,
                                    allow_images=style != 1 or depth < 3,
                                )

    def test_canvas_measures_each_occurrence_and_keeps_parents_simple(
        self,
    ):
        people = {
            "root": FakePerson("root", ["family"], ["parents"]),
            "child": FakePerson("child", ["f2"]),
            "grandchild": FakePerson("grandchild", ["f3"]),
            "great-grandchild": FakePerson("great-grandchild", ["pair"]),
            "father": FakePerson("father"),
        }
        families = {
            "family": FakeFamily("family", ["child"], "root"),
            "f2": FakeFamily("f2", ["grandchild"], "child"),
            "f3": FakeFamily("f3", ["great-grandchild"], "grandchild"),
            "pair": FakeFamily("pair", [], "great-grandchild", "root"),
            "parents": FakeFamily("parents", ["root"], "father"),
        }
        db = FakeDb(people, families)
        tree = build_descendant_tree(db, "root", 4)
        parents = build_parent_families(db, tree, True)
        namespace = dict(vars(descendant_layout))
        namespace["Gtk"] = SimpleNamespace(
            StateFlags=SimpleNamespace(NORMAL=0)
        )
        prepare = load_method(
            "descendant_canvas.py", "DescendantCanvas", "_prepare", namespace
        )
        set_scene = load_method(
            "descendant_canvas.py", "DescendantCanvas", "set_scene"
        )

        def create(
            _context,
            _font,
            _handle,
            simplified=False,
            maxlines=3,
            **_options,
        ):
            size = (
                (140, 35)
                if simplified
                else {1: (120, 25), 2: (140, 35), 3: (180, 60), 5: (300, 90)}[
                    maxlines
                ]
            )
            return SimpleNamespace(size=size)

        factory = Mock()
        factory.create.side_effect = create
        factory.create_marriage_date.return_value = None
        canvas = SimpleNamespace(
            box_factory=factory,
            _clicks=Mock(),
            set_size_request=Mock(),
            queue_draw=Mock(),
            get_style_context=Mock(),
        )
        for style, root_lines, root_size, partner_lines, partner_size in (
            (1, 3, (180, 60), 2, (140, 35)),
            (2, 5, (300, 90), 5, (300, 90)),
        ):
            with self.subTest(style=style):
                factory.create.reset_mock()
                context = Mock()
                set_scene(
                    canvas,
                    tree,
                    "horizontal-right",
                    True,
                    False,
                    False,
                    parents,
                    style,
                )
                prepare(canvas, context)
                key = descendant_layout.partner_placement_key(
                    "great-grandchild", "pair"
                )
                self.assertEqual(canvas.nodes["root"][2:], root_size)
                self.assertEqual(canvas.nodes[key][2:], partner_size)
                self.assertEqual(
                    canvas.nodes[
                        descendant_layout.parent_placement_key(
                            "parents", "father"
                        )
                    ][2:],
                    (140, 35),
                )
                font = (
                    canvas.get_style_context.return_value.get_font.return_value
                )
                factory.create.assert_any_call(
                    context,
                    font,
                    "root",
                    maxlines=root_lines,
                    allow_images=True,
                )
                factory.create.assert_any_call(
                    context,
                    font,
                    "root",
                    maxlines=partner_lines,
                    allow_images=style != 1,
                )
                factory.create.assert_any_call(
                    context, font, "father", simplified=True
                )

    def test_shared_family_canvas_keeps_both_partner_occurrences(self):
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
        namespace = dict(vars(descendant_layout))
        namespace["Gtk"] = SimpleNamespace(
            StateFlags=SimpleNamespace(NORMAL=0)
        )
        scheduled_scrolls = []
        namespace["GLib"] = SimpleNamespace(idle_add=scheduled_scrolls.append)
        prepare = load_method(
            "descendant_canvas.py", "DescendantCanvas", "_prepare", namespace
        )
        set_scene = load_method(
            "descendant_canvas.py", "DescendantCanvas", "set_scene"
        )

        class Box:
            size = (120, 25)

            def __init__(self, handle):
                self.handle = handle

        factory = SimpleNamespace(
            create=lambda _context, _font, handle, **_options: Box(handle),
            create_marriage_date=lambda *_args: SimpleNamespace(
                get_pixel_size=lambda: (100, 20)
            ),
        )
        canvas = SimpleNamespace(
            box_factory=factory,
            _clicks=Mock(),
            set_size_request=Mock(),
            queue_draw=Mock(),
            get_style_context=Mock(
                return_value=SimpleNamespace(get_font=Mock())
            ),
            _scroll_to_root=False,
            _scroll_root_into_view=Mock(),
        )
        set_scene(canvas, tree, "horizontal-right", True, True, True)
        prepare(canvas, Mock())
        first = ("cousin1", "shared-family")
        second = ("cousin2", "shared-family")

        self.assertIn(first, canvas.nodes)
        self.assertIn(second, canvas.nodes)
        self.assertIn(first, canvas.marriage_labels)
        self.assertIn(second, canvas.marriage_labels)
        self.assertEqual(canvas.placement_handles[first], "cousin2")
        self.assertEqual(canvas.placement_handles[second], "cousin1")
        self.assertEqual(canvas.boxes[first].handle, "cousin2")
        self.assertEqual(canvas.boxes[second].handle, "cousin1")
        self.assertEqual(scheduled_scrolls, [])
        self.assertTrue(canvas._scroll_to_root)

    def test_scroll_callback_uses_root_rectangle_and_scrolled_window(self):
        scroll_to_rect_mock = Mock()
        scrolled_window = SimpleNamespace(
            get_hadjustment=Mock(return_value="horizontal"),
            get_vadjustment=Mock(return_value="vertical"),
        )
        scroll = load_method(
            "descendant_canvas.py",
            "DescendantCanvas",
            "_scroll_root_into_view",
            {
                "Gtk": SimpleNamespace(ScrolledWindow=object),
                "scroll_to_rect": scroll_to_rect_mock,
            },
        )
        canvas = SimpleNamespace(
            tree=SimpleNamespace(handle="root"),
            nodes={"root": (1690, 850, 200, 80)},
            get_ancestor=Mock(return_value=scrolled_window),
        )

        self.assertFalse(scroll(canvas))

        scroll_to_rect_mock.assert_called_once_with(
            (1690, 850, 200, 80), "horizontal", "vertical"
        )

    def test_canvas_requires_both_options_and_clears_previous_dates(self):
        people = {
            "root": FakePerson("root", ["family"]),
            "partner": FakePerson("partner"),
        }
        tree = build_descendant_tree(
            FakeDb(
                people, {"family": FakeFamily("family", [], "root", "partner")}
            ),
            "root",
            2,
        )
        namespace = dict(vars(descendant_layout))
        namespace["Gtk"] = SimpleNamespace(
            StateFlags=SimpleNamespace(NORMAL=0)
        )
        prepare = load_method(
            "descendant_canvas.py", "DescendantCanvas", "_prepare", namespace
        )
        set_scene = load_method(
            "descendant_canvas.py", "DescendantCanvas", "set_scene"
        )
        factory = Mock()
        factory.create.return_value = SimpleNamespace(size=(120, 25))
        factory.create_marriage_date.return_value = Mock()
        factory.create_marriage_date.return_value.get_pixel_size.return_value = (
            150,
            20,
        )
        canvas = SimpleNamespace(
            box_factory=factory,
            _clicks=Mock(),
            set_size_request=Mock(),
            queue_draw=Mock(),
            get_style_context=Mock(),
            _scroll_to_root=False,
        )
        for spouses, marriage_data in (
            (True, True),
            (True, False),
            (False, True),
            (False, False),
            (True, True),
        ):
            with self.subTest(spouses=spouses, marriage_data=marriage_data):
                factory.create_marriage_date.reset_mock()
                set_scene(
                    canvas, tree, "horizontal-right", spouses, marriage_data
                )
                prepare(canvas, Mock())
                if spouses and marriage_data:
                    self.assertEqual(
                        set(canvas.marriage_labels), {("root", "family")}
                    )
                    factory.create_marriage_date.assert_called_once()
                else:
                    self.assertEqual(canvas.marriage_layouts, {})
                    self.assertEqual(canvas.marriage_labels, {})
                    factory.create_marriage_date.assert_not_called()
        factory.create_marriage_date.return_value = None
        set_scene(canvas, tree, "horizontal-right")
        prepare(canvas, Mock())
        self.assertEqual(canvas.marriage_labels, {})
        set_scene(canvas, None, "horizontal-right")
        self.assertEqual(canvas.marriage_layouts, {})
        self.assertEqual(canvas.marriage_labels, {})

    def test_only_dated_marriages_produce_formatted_date_text(self):
        get_event_ref = Mock()
        get_date = Mock(return_value="before <2000> & after 1900")
        pango = Mock()
        create_date = load_method(
            "person_box.py",
            "PersonBoxFactory",
            "create_marriage_date",
            {
                "EventType": SimpleNamespace(MARRIAGE="marriage"),
                "get_event_ref": get_event_ref,
                "get_date": get_date,
                "PangoCairo": pango,
                "escape": escape,
            },
        )
        db = Mock()
        factory = SimpleNamespace(
            dbstate=SimpleNamespace(db=db),
            format_helper=SimpleNamespace(marr="<marriage &>"),
        )
        event = Mock()
        for reference, marriage, empty in (
            (None, None, True),
            (SimpleNamespace(ref="event"), None, True),
            (SimpleNamespace(ref="event"), event, True),
            (SimpleNamespace(ref="event"), event, False),
        ):
            with self.subTest(reference=reference, empty=empty):
                get_event_ref.return_value = reference
                db.get_event_from_handle.return_value = marriage
                event.get_date_object.return_value.is_empty.return_value = (
                    empty
                )
                pango.reset_mock()
                result = create_date(factory, "context", "font", "family")
                get_event_ref.assert_called_with(
                    db, db.get_family_from_handle.return_value, "marriage"
                )
                if marriage is not None and not empty:
                    self.assertIs(result, pango.create_layout.return_value)
                    result.set_markup.assert_called_once_with(
                        "<small>&lt;marriage &amp;&gt; "
                        "before &lt;2000&gt; &amp; after 1900</small>",
                        -1,
                    )
                    get_date.assert_called_with(marriage)
                else:
                    self.assertIsNone(result)
                    pango.create_layout.assert_not_called()


class TestPersonBoxDisplay(unittest.TestCase):
    def test_compact_details_preserve_birth_places_and_recorded_death(self):
        pango = Mock()
        person_box = Mock()
        death = Mock()
        create = load_method(
            "person_box.py",
            "PersonBoxFactory",
            "create",
            {
                "probably_alive": Mock(return_value=True),
                "get_death_or_fallback": Mock(return_value=death),
                "PangoCairo": pango,
                "PersonBox": person_box,
                "PERSON_LINES": 3,
                "color_graph_box": lambda _alive, _gender: ("bg", "border"),
                "hex_to_rgb_float": lambda color: color,
            },
        )
        db = Mock()
        helper = Mock()
        factory = SimpleNamespace(
            dbstate=SimpleNamespace(db=db),
            format_helper=helper,
            show_images=True,
            show_tags=False,
            _get_image=Mock(return_value="photo"),
        )
        for lines, text, empty, expected, photos in (
            (
                5,
                "Name\n* 1900\n  Birth place\n+ \n  ",
                True,
                "Name\n* 1900\n  Birth place",
                True,
            ),
            (
                5,
                "Name\n* 1900\n  Birth place\n+ 1980\n  Death place",
                False,
                "Name\n* 1900\n  Birth place\n+ 1980\n  Death place",
                True,
            ),
            (1, "Name", True, "Name", False),
        ):
            with self.subTest(lines=lines, empty=empty):
                death.get_date_object.return_value.is_empty.return_value = (
                    empty
                )
                helper.format_person.return_value = text
                pango.reset_mock()
                factory._get_image.reset_mock()
                create(
                    factory,
                    "context",
                    "font",
                    "person",
                    maxlines=lines,
                    allow_images=photos,
                )
                helper.format_person.assert_called_with(
                    db.get_person_from_handle.return_value, lines, True
                )
                pango.create_layout.return_value.set_markup.assert_called_once_with(
                    expected, -1
                )
                self.assertEqual(factory._get_image.called, photos)
                self.assertEqual(
                    person_box.call_args.args[1], "photo" if photos else None
                )

    def test_loop_error_shows_unknown_status_and_preserves_death_date(self):
        class DatabaseError(Exception):
            pass

        try:
            try:
                raise RecursionError("recursion limit")
            except RecursionError as error:
                raise DatabaseError(
                    "Loop in descendants of <person>"
                ) from error
        except DatabaseError as error:
            loop_error = error

        probably_alive = Mock(side_effect=loop_error)
        get_death = Mock()
        pango = Mock()
        person_box = Mock()
        colors = Mock(return_value=("neutral", "border"))
        create = load_method(
            "person_box.py",
            "PersonBoxFactory",
            "create",
            {
                "probably_alive": probably_alive,
                "DatabaseError": DatabaseError,
                "get_birth_or_fallback": Mock(return_value=None),
                "get_death_or_fallback": get_death,
                "PangoCairo": pango,
                "PersonBox": person_box,
                "PERSON_LINES": 3,
                "color_graph_box": colors,
                "hex_to_rgb_float": lambda color: color,
                "escape": escape,
                "_": lambda message: message,
            },
        )
        db = Mock()
        helper = Mock()
        factory = SimpleNamespace(
            dbstate=SimpleNamespace(db=db),
            format_helper=helper,
            show_images=False,
            show_tags=True,
            _tag_color=Mock(),
            life_years=load_method(
                "person_box.py", "PersonBoxFactory", "life_years"
            ),
            _event_year=load_method(
                "person_box.py", "PersonBoxFactory", "_event_year"
            ),
        )
        death = Mock()
        for maxlines in (3, 2):
            for date_recorded in (False, True):
                with self.subTest(
                    maxlines=maxlines, date_recorded=date_recorded
                ):
                    death.get_date_object.return_value.is_empty.return_value = (
                        not date_recorded
                    )
                    death.get_date_object.return_value.get_year.return_value = (
                        1980 if date_recorded else 0
                    )
                    get_death.return_value = death
                    text = (
                        "Name\n* 1900\n+ " + ("1980" if date_recorded else "")
                        if maxlines == 3
                        else "Name"
                    )
                    helper.format_person.return_value = text
                    pango.reset_mock()
                    create(
                        factory, "context", "font", "person", maxlines=maxlines
                    )
                    if maxlines == 2 and date_recorded:
                        text += "\n-1980"
                    elif maxlines == 3 and not date_recorded:
                        text = "Name\n* 1900"
                    pango.create_layout.return_value.set_markup.assert_called_once_with(
                        text
                        + "\nLife status unknown"
                        + "\nLoop in descendants of &lt;person&gt;",
                        -1,
                    )
                    self.assertIsNone(person_box.call_args.args[2])
                    colors.assert_called_with(None, None)
                    factory._tag_color.assert_not_called()

        for error in (DatabaseError("database failure"), RuntimeError("bug")):
            with self.subTest(error=error):
                probably_alive.side_effect = error
                with self.assertRaises(type(error)):
                    create(factory, "context", "font", "person")

    def test_deceased_mark_is_only_drawn_for_deceased_people(self):
        draw = load_method(
            "person_box.py",
            "PersonBox",
            "draw",
            {
                "get_contrast_color": lambda color: color,
                "PangoCairo": Mock(),
            },
        )
        for alive in (True, False, None):
            with self.subTest(alive=alive):
                context = Mock()
                box = SimpleNamespace(
                    _path=Mock(),
                    bordercolor=(0, 0, 0),
                    bgcolor=(1, 1, 1),
                    image=None,
                    alive=alive,
                    textlayout=Mock(),
                )
                draw(box, context, 0, 0, 100, 100)
                self.assertEqual(
                    (0, 10)
                    in [call.args for call in context.move_to.call_args_list],
                    alive is False,
                )

    def test_death_line_is_hidden_only_for_living_people_without_death_date(
        self,
    ):
        probably_alive = Mock()
        get_death = Mock()
        pango = Mock()
        person_box = Mock()
        create = load_method(
            "person_box.py",
            "PersonBoxFactory",
            "create",
            {
                "probably_alive": probably_alive,
                "get_death_or_fallback": get_death,
                "PangoCairo": pango,
                "PersonBox": person_box,
                "PERSON_LINES": 3,
                "color_graph_box": lambda _alive, _gender: ("bg", "border"),
                "hex_to_rgb_float": lambda color: color,
            },
        )
        db = Mock()
        helper = Mock()
        factory = SimpleNamespace(
            dbstate=SimpleNamespace(db=db),
            format_helper=helper,
            show_images=False,
            show_tags=False,
        )
        undated_death = Mock()
        undated_death.get_date_object.return_value.is_empty.return_value = True
        dated_death = Mock()
        dated_death.get_date_object.return_value.is_empty.return_value = False
        person_text = "Name &amp; partner\n* <i>1900</i>\n+ "
        for alive, death, text in (
            (True, None, person_text),
            (True, undated_death, person_text),
            (False, None, person_text),
            (False, undated_death, person_text),
            (False, dated_death, person_text + "<i>1980</i>"),
            (True, dated_death, person_text + "<i>1980</i>"),
        ):
            with self.subTest(alive=alive, death=death):
                probably_alive.return_value = alive
                get_death.return_value = death
                helper.format_person.return_value = text
                pango.reset_mock()
                person_box.reset_mock()
                box = create(factory, "context", "font", "person")
                expected = (
                    text.rsplit("\n", 1)[0]
                    if alive and death is not dated_death
                    else text
                )
                pango.create_layout.return_value.set_markup.assert_called_once_with(
                    expected, -1
                )
                helper.format_person.assert_called_with(
                    db.get_person_from_handle.return_value, 3, True
                )
                self.assertIs(box, person_box.return_value)
                self.assertIs(person_box.call_args.args[2], alive)

    def test_simplified_box_shows_name_and_life_years_without_image(self):
        life_years = load_method(
            "person_box.py", "PersonBoxFactory", "life_years"
        )
        self.assertEqual(life_years(1941, 2026), "1941-2026")
        self.assertEqual(life_years(1941, 0), "1941-")
        self.assertEqual(life_years(0, 2026), "-2026")
        self.assertEqual(life_years(0, 0), "")

        def event(year):
            item = Mock()
            item.get_date_object.return_value.get_year.return_value = year
            return item

        pango = Mock()
        person_box = Mock()
        create = load_method(
            "person_box.py",
            "PersonBoxFactory",
            "create",
            {
                "probably_alive": Mock(return_value=False),
                "get_birth_or_fallback": Mock(return_value=event(1941)),
                "get_death_or_fallback": Mock(return_value=event(2026)),
                "PangoCairo": pango,
                "PersonBox": person_box,
                "PERSON_LINES": 3,
                "escape": lambda text: text,
                "color_graph_box": lambda _alive, _gender: ("bg", "border"),
                "hex_to_rgb_float": lambda color: color,
            },
        )
        db = Mock()
        helper = Mock()
        helper.format_person.return_value = "Name"
        factory = SimpleNamespace(
            dbstate=SimpleNamespace(db=db),
            format_helper=helper,
            show_images=True,
            show_tags=False,
            life_years=life_years,
            _event_year=lambda item: (
                item.get_date_object().get_year() if item else 0
            ),
            _get_image=Mock(return_value="image"),
        )

        for simplified, maxlines in ((True, 3), (False, 2)):
            for birth, death, expected in (
                (event(1941), event(2026), "Name\n1941-2026"),
                (event(1941), None, "Name\n1941-"),
                (None, event(2026), "Name\n-2026"),
                (None, None, "Name"),
            ):
                with self.subTest(simplified=simplified, expected=expected):
                    create.__globals__[
                        "get_birth_or_fallback"
                    ].return_value = birth
                    create.__globals__[
                        "get_death_or_fallback"
                    ].return_value = death
                    helper.format_person.reset_mock()
                    pango.reset_mock()
                    create(
                        factory,
                        "context",
                        "font",
                        "person",
                        simplified=simplified,
                        maxlines=maxlines,
                    )
                    helper.format_person.assert_called_once_with(
                        db.get_person_from_handle.return_value, 1, True
                    )
                    pango.create_layout.return_value.set_markup.assert_called_once_with(
                        expected, -1
                    )
                    factory._get_image.assert_not_called()
                    self.assertIsNone(person_box.call_args.args[1])
                    self.assertIs(person_box.call_args.args[2], False)


class TestParentFamilies(unittest.TestCase):
    @staticmethod
    def _db():
        people = {
            "root": FakePerson("root", ["f1", "f2"], ["pr", "other"]),
            "p1": FakePerson("p1", ["f1"], ["pp1"]),
            "p2": FakePerson("p2", ["f2"], ["pr"]),
            "child": FakePerson("child", [], ["f1"]),
            "father": FakePerson("father", ["pr"]),
            "mother": FakePerson("mother", ["pr"]),
            "father1": FakePerson("father1", ["pp1"]),
        }
        families = {
            "f1": FakeFamily("f1", ["child"], "root", "p1"),
            "f2": FakeFamily("f2", [], "root", "p2"),
            "pr": FakeFamily("pr", ["root", "p2"], "father", "mother"),
            "pp1": FakeFamily("pp1", ["p1"], "father1", "missing"),
            "other": FakeFamily("other", ["root"], "stepfather"),
        }
        return FakeDb(people, families)

    def test_main_parents_of_root_and_partners(self):
        db = self._db()
        tree = build_descendant_tree(db, "root", 3)

        families = build_parent_families(db, tree, True)

        self.assertEqual(
            [
                (item.handle, item.parent_handles, item.child_handles)
                for item in families
            ],
            [
                ("pr", ["father", "mother"], ["root", "p2"]),
                ("pp1", ["father1"], ["p1"]),
            ],
        )

    def test_hidden_spouses_show_only_root_parents(self):
        db = self._db()
        tree = build_descendant_tree(db, "root", 3)

        families = build_parent_families(db, tree, False)

        self.assertEqual([item.handle for item in families], ["pr"])
        self.assertEqual(families[0].child_handles, ["root"])

    def test_displayed_people_are_not_repeated_as_parents(self):
        people = {
            "root": FakePerson("root", ["f1"], ["pp"]),
            "partner": FakePerson("partner", ["f1", "pp"]),
            "mother": FakePerson("mother", ["pp"]),
        }
        families = {
            "f1": FakeFamily("f1", [], "root", "partner"),
            "pp": FakeFamily("pp", ["root"], "partner", "mother"),
        }
        db = FakeDb(people, families)
        tree = build_descendant_tree(db, "root", 3)

        shown = build_parent_families(db, tree, True)
        hidden = build_parent_families(db, tree, False)

        self.assertEqual(shown[0].parent_handles, ["mother"])
        self.assertEqual(hidden[0].parent_handles, ["partner", "mother"])
        self.assertEqual(build_parent_families(db, None, True), [])


if __name__ == "__main__":
    unittest.main()
