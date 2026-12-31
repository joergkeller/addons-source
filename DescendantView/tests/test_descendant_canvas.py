# Copyright (C) 2026 Jörg Keller
#
# This program is free software; you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation; either version 2 of the License, or
# (at your option) any later version.
#

"""GTK-backed scene snapshots and view output integration."""

import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

try:
    import cairo
    from gi.repository import Gio, Gtk
except ImportError as import_error:
    raise unittest.SkipTest(
        "Gramps/GTK/Cairo is unavailable: %s" % import_error
    ) from import_error

if Gtk.get_major_version() != 3 or not Gtk.init_check()[0]:
    raise unittest.SkipTest("A GTK 3 display is unavailable")

ADDON_DIR = str(Path(__file__).resolve().parent.parent)
if ADDON_DIR not in sys.path:
    sys.path.insert(0, ADDON_DIR)

try:
    from gramps.gui.utils import PangoCairo
    from DescendantView import DescendantView
    from gramps.gui.uimanager import UIManager
    from descendant_canvas import DescendantCanvas
    from descendant_output import SceneSnapshot, export_scene
    from descendant_tree import build_descendant_tree, build_parent_families
    from tests.fakes import FakeDb, FakeFamily, FakePerson
except ImportError as import_error:
    raise unittest.SkipTest(
        "Gramps GUI modules are unavailable: %s" % import_error
    ) from import_error

BASE_UI = """\
<interface>
  <menu id="menubar">
    <section id="menubar-update">
      <submenu id="m1">
        <attribute name="label" translatable="yes">_Family Trees</attribute>
        <section id="ftree">
          <item>
            <attribute name="action">win.Export</attribute>
            <attribute name="label" translatable="yes">_Export...</attribute>
          </item>
        </section>
        <section><placeholder id="LocalExport"/></section>
      </submenu>
      <submenu id="m2">
        <attribute name="label" translatable="yes">_Go</attribute>
        <section><placeholder id="CommonGo"/></section>
      </submenu>
      <submenu id="m3">
        <attribute name="label" translatable="yes">_Edit</attribute>
        <section id="AddEditBook"/>
      </submenu>
    </section>
  </menu>
  <object class="GtkToolbar" id="ToolBar">
    <placeholder id="CommonNavigation"/>
    <placeholder id="BarCommonEdit"/>
  </object>
</interface>
"""


class Box:
    size = (180, 60)

    @staticmethod
    def draw(context, x, y, width, height):
        context.set_source_rgb(0.2, 0.4, 0.6)
        context.rectangle(x, y, width, height)
        context.fill()


class BoxFactory:
    @staticmethod
    def create(*_args, **_kwargs):
        return Box()

    @staticmethod
    def create_marriage_date(context, _font, _family):
        layout = PangoCairo.create_layout(context)
        layout.set_text("2001-06-12", -1)
        return layout


class TestCanvasSnapshot(unittest.TestCase):
    def setUp(self):
        self.canvas = DescendantCanvas(BoxFactory(), Mock())
        self.window = Gtk.ScrolledWindow()
        self.window.add(self.canvas)
        self.addCleanup(self.window.destroy)
        people = {
            "root": FakePerson("root", ["family"], ["parents"]),
            "partner": FakePerson("partner"),
            "parent": FakePerson("parent"),
            "a": FakePerson("a", ["children"]),
            "b": FakePerson("b"),
            "a1": FakePerson("a1"),
            "a2": FakePerson("a2"),
        }
        families = {
            "family": FakeFamily("family", ["a", "b"], "root", "partner"),
            "children": FakeFamily("children", ["a1", "a2"], "a"),
            "parents": FakeFamily("parents", ["root"], "parent"),
        }
        db = FakeDb(people, families)
        self.tree = build_descendant_tree(db, "root", 3)
        self.parents = build_parent_families(db, self.tree, True)

    def test_pending_scene_snapshot_covers_all_geometry_in_all_directions(
        self,
    ):
        for direction in (
            "horizontal-right",
            "horizontal-left",
            "vertical-down",
            "vertical-up",
        ):
            with self.subTest(direction=direction):
                self.canvas.set_scene(
                    self.tree, direction, parent_families=self.parents
                )
                snapshot = self.canvas.snapshot()
                self.assertGreater(snapshot.width, 180)
                self.assertGreater(snapshot.height, 60)
                self.assertIn("a2", self.canvas.nodes)
                self.assertIn(
                    "partner", self.canvas.placement_handles.values()
                )
                self.assertIn("parent", self.canvas.placement_handles.values())
                self.assertTrue(self.canvas.marriage_labels)
                for x, y, width, height in list(
                    self.canvas.nodes.values()
                ) + list(self.canvas.marriage_labels.values()):
                    self.assertLessEqual(x + width, snapshot.width)
                    self.assertLessEqual(y + height, snapshot.height)
                for route in self.canvas.routes + self.canvas.partner_routes:
                    for x1, y1, x2, y2 in route:
                        self.assertLessEqual(max(x1, x2), snapshot.width)
                        self.assertLessEqual(max(y1, y2), snapshot.height)

    def test_snapshot_does_not_resize_or_scroll_and_screen_draw_finishes_layout(
        self,
    ):
        self.canvas.set_scene(
            self.tree,
            "horizontal-right",
            scroll_to_root=True,
            parent_families=self.parents,
        )
        size_request = self.canvas.get_size_request()
        scroll = (
            self.window.get_hadjustment().get_value(),
            self.window.get_vadjustment().get_value(),
        )
        with patch("descendant_canvas.GLib.idle_add") as idle:
            snapshot = self.canvas.snapshot()
            self.assertEqual(self.canvas.get_size_request(), size_request)
            self.assertEqual(
                (
                    self.window.get_hadjustment().get_value(),
                    self.window.get_vadjustment().get_value(),
                ),
                scroll,
            )
            self.assertTrue(self.canvas._scroll_to_root)
            idle.assert_not_called()
            geometry = dict(self.canvas.nodes)
            self.canvas.draw(None, cairo.Context(snapshot.surface))
            self.assertEqual(self.canvas.nodes, geometry)
            self.assertEqual(
                self.canvas.get_size_request(), self.canvas.scene_size
            )
            idle.assert_called_once()

    def test_snapshot_survives_navigation_and_scene_changes(self):
        self.canvas.set_scene(self.tree, "horizontal-right")
        snapshot = self.canvas.snapshot()
        with tempfile.TemporaryDirectory() as directory:
            before = Path(directory) / "before.png"
            after = Path(directory) / "after.png"
            export_scene(snapshot, before, "png")
            self.canvas.set_scene(None, "vertical-up")
            export_scene(snapshot, after, "png")
            self.assertEqual(before.read_bytes(), after.read_bytes())


class TestViewOutput(unittest.TestCase):
    def setUp(self):
        surface = cairo.RecordingSurface(cairo.CONTENT_COLOR_ALPHA, None)
        self.snapshot = SceneSnapshot(surface, 320, 240, 96)
        self.view = SimpleNamespace(
            _output_snapshot=Mock(return_value=self.snapshot),
            uistate=SimpleNamespace(window=None),
            print_settings=None,
            print_page_setup=None,
        )
        self.chooser = Mock()
        self.chooser.run.return_value = Gtk.ResponseType.ACCEPT
        self.chooser.get_filter.side_effect = (
            lambda: self.chooser.add_filter.call_args_list[1].args[0]
        )
        self.chooser.get_filename.return_value = "/tmp/tree.PDF"

    def test_export_cancel_does_not_write_and_destroys_chooser(self):
        self.chooser.run.return_value = Gtk.ResponseType.CANCEL
        with patch(
            "DescendantView.Gtk.FileChooserDialog", return_value=self.chooser
        ), patch("DescendantView.export_scene") as write:
            DescendantView.exportview(self.view)
        write.assert_not_called()
        self.chooser.destroy.assert_called_once()

    def test_declined_overwrite_checks_normalized_filename_and_does_not_write(
        self,
    ):
        question = Mock()
        question.run.return_value = False
        with patch(
            "DescendantView.Gtk.FileChooserDialog", return_value=self.chooser
        ), patch(
            "DescendantView.os.path.exists", return_value=True
        ) as exists, patch(
            "DescendantView.QuestionDialog2", return_value=question
        ), patch(
            "DescendantView.export_scene"
        ) as write:
            DescendantView.exportview(self.view)
        exists.assert_called_once_with("/tmp/tree.png")
        write.assert_not_called()
        self.chooser.destroy.assert_called_once()

    def test_output_actions_are_enabled_for_readonly_tree_and_disabled_when_empty(
        self,
    ):
        canvas = SimpleNamespace(tree=object())
        view = SimpleNamespace(
            output_actions=object(),
            canvas=canvas,
            uimanager=Mock(),
            dbstate=SimpleNamespace(
                is_open=lambda: True, db=SimpleNamespace(readonly=True)
            ),
        )
        DescendantView._update_output_actions(view)
        view.uimanager.set_actions_sensitive.assert_called_with(
            view.output_actions, True
        )
        canvas.tree = None
        DescendantView._update_output_actions(view)
        view.uimanager.set_actions_sensitive.assert_called_with(
            view.output_actions, False
        )

    def test_direct_empty_tree_activation_reports_an_error(self):
        view = SimpleNamespace(
            dbstate=SimpleNamespace(is_open=lambda: True),
            canvas=SimpleNamespace(tree=None),
            uistate=SimpleNamespace(window=None),
        )
        with patch("DescendantView.ErrorDialog") as error:
            self.assertIsNone(DescendantView._output_snapshot(view))
        error.assert_called_once()

    def test_failed_scene_capture_reports_an_error_before_opening_save_dialog(
        self,
    ):
        view = SimpleNamespace(
            dbstate=SimpleNamespace(is_open=lambda: True),
            canvas=SimpleNamespace(
                tree=object(),
                snapshot=Mock(side_effect=ValueError("Empty geometry")),
            ),
            uistate=SimpleNamespace(window=None),
        )
        with patch("DescendantView.ErrorDialog") as error, patch(
            "DescendantView.LOG"
        ):
            self.assertIsNone(DescendantView._output_snapshot(view))
        error.assert_called_once()

    def test_native_print_cancel_does_not_store_settings(self):
        operation = Mock()
        operation.run.return_value = Gtk.PrintOperationResult.CANCEL
        with patch(
            "DescendantView.Gtk.PrintOperation", return_value=operation
        ):
            DescendantView.printview(self.view)
        operation.set_n_pages.assert_called_once_with(1)
        operation.get_print_settings.assert_not_called()
        self.assertIsNone(self.view.print_settings)

    def test_native_print_operation_renders_one_page_and_saves_settings(self):
        with tempfile.TemporaryDirectory() as directory:
            filename = Path(directory) / "printed.pdf"
            operation = Gtk.PrintOperation()
            operation.set_export_filename(str(filename))
            native_run = operation.run
            gtk = SimpleNamespace(
                PrintOperation=lambda: operation,
                PageSetup=Gtk.PageSetup,
                Unit=Gtk.Unit,
                PageOrientation=Gtk.PageOrientation,
                PrintOperationAction=Gtk.PrintOperationAction,
                PrintOperationResult=Gtk.PrintOperationResult,
            )
            with patch("DescendantView.Gtk", gtk), patch.object(
                operation,
                "run",
                side_effect=lambda _action, parent: native_run(
                    Gtk.PrintOperationAction.EXPORT, parent
                ),
            ), patch("DescendantView.ErrorDialog") as error:
                DescendantView.printview(self.view)
            error.assert_not_called()
            self.assertTrue(filename.read_bytes().startswith(b"%PDF-"))
            self.assertEqual(operation.get_property("n-pages"), 1)
            self.assertIsNotNone(self.view.print_settings)
            self.assertIsNotNone(self.view.print_page_setup)

    def test_print_callback_failure_is_reported_even_if_native_run_returns_apply(
        self,
    ):
        operation = Mock()

        def run(*_args):
            draw_page = operation.connect.call_args.args[1]
            draw_page(operation, Mock(), 0)
            return Gtk.PrintOperationResult.APPLY

        operation.run.side_effect = run
        with patch(
            "DescendantView.Gtk.PrintOperation", return_value=operation
        ), patch(
            "DescendantView.draw_print_page",
            side_effect=cairo.Error("Cannot draw"),
        ), patch(
            "DescendantView.ErrorDialog"
        ) as error, patch(
            "DescendantView.LOG"
        ):
            DescendantView.printview(self.view)
        operation.cancel.assert_called_once()
        error.assert_called_once()
        operation.get_print_settings.assert_not_called()


class TestNativeOutputActions(unittest.TestCase):
    def test_family_trees_and_toolbar_actions_work_with_readonly_database(
        self,
    ):
        app = Mock()
        app.get_actions_for_accel.return_value = []
        manager = UIManager(app, BASE_UI)
        view = SimpleNamespace(
            exportview=Mock(),
            printview=Mock(),
            _add_action_group=Mock(),
            canvas=SimpleNamespace(tree=None),
            uimanager=manager,
            dbstate=SimpleNamespace(
                is_open=lambda: True, db=SimpleNamespace(readonly=True)
            ),
        )
        with patch("DescendantView.NavigationView.define_actions"):
            DescendantView.define_actions(view)
        group = Gio.SimpleActionGroup()
        manager.insert_action_group(view.output_actions, group)
        manager.add_ui_from_string(DescendantView.additional_ui)
        manager.show_groups = ["RO"]
        manager.update_menu(init=True)
        toolbar = manager.builder.get_object("ToolBar")
        self.addCleanup(toolbar.destroy)
        toolbar_actions = [
            item.get_action_name()
            for item in toolbar.get_children()
            if isinstance(item, Gtk.ToolButton)
        ]
        self.assertIn("win.ExportDescendantView", toolbar_actions)
        self.assertIn("win.PrintDescendantView", toolbar_actions)
        family_trees = manager.et_xml.find(".//*[@id='m1']")
        menu_actions = [
            item.text
            for item in family_trees.findall(".//attribute[@name='action']")
        ]
        self.assertIn("win.ExportDescendantView", menu_actions)
        self.assertIn("win.PrintDescendantView", menu_actions)
        self.assertIn("win.Export", menu_actions)
        self.assertFalse(
            group.lookup_action("ExportDescendantView").get_enabled()
        )
        view.canvas.tree = object()
        DescendantView._update_output_actions(view)
        self.assertTrue(
            group.lookup_action("ExportDescendantView").get_enabled()
        )
        self.assertTrue(
            group.lookup_action("PrintDescendantView").get_enabled()
        )
        group.lookup_action("ExportDescendantView").activate(None)
        view.exportview.assert_called_once()
        view.canvas.tree = None
        DescendantView._update_output_actions(view)
        self.assertFalse(
            group.lookup_action("PrintDescendantView").get_enabled()
        )


if __name__ == "__main__":
    unittest.main()
