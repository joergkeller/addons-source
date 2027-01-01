#
# Copyright (C) 2026 Jörg Keller
#
# This program is free software; you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation; either version 2 of the License, or
# (at your option) any later version.
#

# ------------------------------------------------------------------------
# Standard Python modules
# ------------------------------------------------------------------------
import logging
import os
from html import escape
from typing import ClassVar

# ------------------------------------------------------------------------
# GTK/Gnome modules
# ------------------------------------------------------------------------
import cairo
from gi.repository import GLib, Gtk

# ------------------------------------------------------------------------
# Gramps modules
# ------------------------------------------------------------------------
from gramps.gen.config import config
from gramps.gen.const import GRAMPS_LOCALE
from gramps.gen.utils.libformatting import FormattingHelper
from gramps.gui.dialog import ErrorDialog, QuestionDialog2
from gramps.gui.uimanager import ActionGroup
from gramps.gui.views.navigationview import NavigationView
from gramps.gui.views.bookmarks import PersonBookmarks

from descendant_canvas import DescendantCanvas
from descendant_layout import direction_name
from descendant_output import draw_print_page, export_scene, output_filename
from descendant_tree import (
    build_descendant_tree,
    build_parent_families,
    collapse_descendants,
)
from person_box import PersonBoxFactory
from person_menu import PersonMenu

try:
    _trans = GRAMPS_LOCALE.get_addon_translator(__file__)
except ValueError:
    _trans = GRAMPS_LOCALE.translation
_ = _trans.gettext

LOG = logging.getLogger(__name__)


class DescendantView(NavigationView):
    """View descendants of the active person."""

    CONFIGSETTINGS = (
        ("interface.descendantview-tree-depth", 3),
        ("interface.descendantview-tree-style", 0),
        ("interface.descendantview-tree-direction", 2),
        ("interface.descendantview-show-images", True),
        ("interface.descendantview-show-tags", False),
        ("interface.descendantview-show-spouses", True),
        ("interface.descendantview-sort-children-partner", False),
        ("interface.descendantview-show-marriage-data", True),
        ("interface.descendantview-show-parents", True),
        ("interface.descendantview-show-only-male-descendants", False),
    )

    def __init__(self, pdata, dbstate, uistate, nav_group=0):
        super().__init__(
            _("Descendants"),
            pdata,
            dbstate,
            uistate,
            PersonBookmarks,
            nav_group,
        )
        self.dirty: bool  # Initialized by Gramps' PageView.
        self.dbstate = dbstate
        self.uistate = uistate
        self.scrolledwindow = None
        self.canvas = None
        self.output_actions = None
        self.print_settings = None
        self.print_page_setup = None
        self._collapsed_descendants = set()
        self._tree_root_handle = None
        self.format_helper = FormattingHelper(dbstate, uistate)
        self.person_menu = PersonMenu(self, self.format_helper)
        self.box_factory = PersonBoxFactory(
            dbstate,
            self.format_helper,
            show_images=self._config.get(
                "interface.descendantview-show-images"
            ),
            show_tags=self._config.get("interface.descendantview-show-tags"),
        )
        self.tree_depth = self._config.get(
            "interface.descendantview-tree-depth"
        )
        self.tree_style = self._config.get(
            "interface.descendantview-tree-style"
        )
        self.tree_direction = self._config.get(
            "interface.descendantview-tree-direction"
        )
        self.show_spouses = self._config.get(
            "interface.descendantview-show-spouses"
        )
        self.sort_children_partner = self._config.get(
            "interface.descendantview-sort-children-partner"
        )
        self.show_marriage_data = self._config.get(
            "interface.descendantview-show-marriage-data"
        )
        self.show_parents = self._config.get(
            "interface.descendantview-show-parents"
        )
        self.show_only_male_descendants = self._config.get(
            "interface.descendantview-show-only-male-descendants"
        )
        self.additional_uis.append(self.additional_ui)
        dbstate.connect("database-changed", self.change_db)
        uistate.connect("nameformat-changed", self.person_rebuild)
        uistate.connect("placeformat-changed", self.person_rebuild)
        uistate.connect("font-changed", self.person_rebuild)

    @staticmethod
    def navigation_type():
        return "Person"

    @staticmethod
    def get_stock():
        return "gramps-pedigree"

    @staticmethod
    def get_viewtype_stock():
        return "gramps-descendant-view"

    @staticmethod
    def can_configure():
        return True

    def on_delete(self):
        self._config.save()
        NavigationView.on_delete(self)

    def define_actions(self):
        NavigationView.define_actions(self)
        self.output_actions = ActionGroup(
            "DescendantOutput",
            [
                ("ExportDescendantView", self.exportview, None),
                (
                    "PrintDescendantView",
                    self.printview,
                    "<PRIMARY><SHIFT>P",
                ),
            ],
        )
        self.output_actions.sensitive = False
        self._add_action_group(self.output_actions)

    def _update_output_actions(self):
        if self.output_actions is not None:
            self.uimanager.set_actions_sensitive(
                self.output_actions,
                self.dbstate.is_open()
                and self.canvas is not None
                and self.canvas.tree is not None,
            )

    def disable_action_group(self):
        NavigationView.disable_action_group(self)
        if self.output_actions is not None:
            self.uimanager.set_actions_sensitive(self.output_actions, False)

    def enable_action_group(self, db):
        NavigationView.enable_action_group(self, db)
        self._update_output_actions()

    def build_widget(self):
        self.scrolledwindow = Gtk.ScrolledWindow()
        self.scrolledwindow.set_policy(
            Gtk.PolicyType.AUTOMATIC,
            Gtk.PolicyType.AUTOMATIC,
        )
        self.canvas = DescendantCanvas(
            self.box_factory,
            self.change_active,
            self.person_menu.popup,
            self.toggle_descendants,
        )
        self.scrolledwindow.add(self.canvas)
        return self.scrolledwindow

    # Go menu, bookmarks and Back/Forward/Home toolbar, as in PedigreeView.
    additional_ui: ClassVar[list[str]] = [
        """
      <placeholder id="LocalExport">
        <item groups="RO">
          <attribute name="action">win.ExportDescendantView</attribute>
          <attribute name="label" translatable="no">%s</attribute>
        </item>
        <item groups="RO">
          <attribute name="action">win.PrintDescendantView</attribute>
          <attribute name="label" translatable="no">%s</attribute>
        </item>
      </placeholder>
"""
        % (
            escape(_("Export Descendant View...")),
            escape(_("Print Descendant View...")),
        ),
        """
    <placeholder id="BarCommonEdit">
      <child groups="RO">
        <object class="GtkToolButton">
          <property name="icon-name">document-save-as</property>
          <property name="action-name">win.ExportDescendantView</property>
          <property name="tooltip_text">%s</property>
          <property name="label">%s</property>
        </object>
        <packing>
          <property name="homogeneous">False</property>
        </packing>
      </child>
      <child groups="RO">
        <object class="GtkToolButton">
          <property name="icon-name">document-print</property>
          <property name="action-name">win.PrintDescendantView</property>
          <property name="tooltip_text">%s</property>
          <property name="label">%s</property>
        </object>
        <packing>
          <property name="homogeneous">False</property>
        </packing>
      </child>
    </placeholder>
"""
        % (
            escape(_("Export the entire descendant tree")),
            escape(_("Export...")),
            escape(_("Print the entire descendant tree")),
            escape(_("Print...")),
        ),
        """
      <placeholder id="CommonGo">
      <section>
        <item>
          <attribute name="action">win.Back</attribute>
          <attribute name="label" translatable="yes">_Back</attribute>
        </item>
        <item>
          <attribute name="action">win.Forward</attribute>
          <attribute name="label" translatable="yes">_Forward</attribute>
        </item>
      </section>
      <section>
        <item>
          <attribute name="action">win.HomePerson</attribute>
          <attribute name="label" translatable="yes">_Home</attribute>
        </item>
      </section>
      </placeholder>
""",
        """
      <section id="AddEditBook">
        <item>
          <attribute name="action">win.AddBook</attribute>
          <attribute name="label" translatable="yes">_Add Bookmark</attribute>
        </item>
        <item>
          <attribute name="action">win.EditBook</attribute>
          <attribute name="label" translatable="no">%s...</attribute>
        </item>
      </section>
""" % _("Organize Bookmarks"),
        """
    <placeholder id='CommonNavigation'>
    <child groups='RO'>
      <object class="GtkToolButton">
        <property name="icon-name">go-previous</property>
        <property name="action-name">win.Back</property>
        <property name="tooltip_text" translatable="yes">"""
        """Go to the previous object in the history</property>
        <property name="label" translatable="yes">_Back</property>
        <property name="use-underline">True</property>
      </object>
      <packing>
        <property name="homogeneous">False</property>
      </packing>
    </child>
    <child groups='RO'>
      <object class="GtkToolButton">
        <property name="icon-name">go-next</property>
        <property name="action-name">win.Forward</property>
        <property name="tooltip_text" translatable="yes">"""
        """Go to the next object in the history</property>
        <property name="label" translatable="yes">_Forward</property>
        <property name="use-underline">True</property>
      </object>
      <packing>
        <property name="homogeneous">False</property>
      </packing>
    </child>
    <child groups='RO'>
      <object class="GtkToolButton">
        <property name="icon-name">go-home</property>
        <property name="action-name">win.HomePerson</property>
        <property name="tooltip_text" translatable="yes">"""
        """Go to the home person</property>
        <property name="label" translatable="yes">_Home</property>
        <property name="use-underline">True</property>
      </object>
      <packing>
        <property name="homogeneous">False</property>
      </packing>
    </child>
    </placeholder>
    """,
    ]

    def build_tree(self):
        """Show the active person's descendants; called when made visible."""
        self.goto_handle(self.get_active(), scroll_to_root=False)

    def goto_handle(self, handle=None, scroll_to_root=True):
        """Show the descendants of the given person as root of the tree."""
        self.dirty = True
        if not self.active or self.canvas is None:
            return
        self.dirty = False
        if handle != self._tree_root_handle:
            self._collapsed_descendants.clear()
            self._tree_root_handle = handle
        tree = build_descendant_tree(
            self.dbstate.db,
            handle,
            self.tree_depth,
            self.sort_children_partner,
            self.show_only_male_descendants,
        )
        display_tree = collapse_descendants(
            tree, self._collapsed_descendants
        )
        parent_families = (
            build_parent_families(self.dbstate.db, tree, self.show_spouses)
            if self.show_parents
            else []
        )
        self.canvas.set_scene(
            display_tree,
            direction_name(self.tree_direction),
            self.show_spouses,
            self.show_marriage_data,
            scroll_to_root,
            parent_families,
            tree_style=self.tree_style,
        )
        self._update_output_actions()
        self.uistate.modify_statusbar(self.dbstate)

    def is_descendants_collapsed(self, handle):
        if (
            handle not in self._collapsed_descendants
            or self.canvas is None
            or self.canvas.tree is None
        ):
            return False
        stack = [self.canvas.tree]
        while stack:
            node = stack.pop()
            if node.handle == handle:
                return any(
                    child.collapse_marker_for == handle
                    for child in node.children
                )
            stack.extend(node.children)
        return False

    def has_displayed_descendants(self, handle):
        if self.canvas is None or self.canvas.tree is None:
            return False
        stack = [self.canvas.tree]
        while stack:
            node = stack.pop()
            if node.handle == handle:
                return bool(node.children)
            stack.extend(node.children)
        return False

    def toggle_descendants(self, handle):
        if self.is_descendants_collapsed(handle):
            self._collapsed_descendants.remove(handle)
        elif self.has_displayed_descendants(handle):
            self._collapsed_descendants.add(handle)
        else:
            return
        self.goto_handle(self.get_active(), scroll_to_root=False)

    def _output_snapshot(self):
        if (
            not self.dbstate.is_open()
            or self.canvas is None
            or self.canvas.tree is None
        ):
            ErrorDialog(
                _("No descendant tree to export or print"),
                _("Select a person to display a descendant tree first."),
                parent=self.uistate.window,
            )
            return None
        try:
            return self.canvas.snapshot()
        except ValueError:
            LOG.exception("Invalid descendant scene geometry")
            ErrorDialog(
                _("Could not render the descendant tree"),
                _("The tree has no drawable content or invalid dimensions."),
                parent=self.uistate.window,
            )
            return None
        except (cairo.Error, GLib.Error, MemoryError) as error:
            LOG.exception("Could not record the descendant tree")
            ErrorDialog(
                _("Could not render the descendant tree"),
                str(error),
                parent=self.uistate.window,
            )
            return None

    def exportview(self, *_args):
        """Save a snapshot of the configured tree, not the visible viewport."""
        snapshot = self._output_snapshot()
        if snapshot is None:
            return
        chooser = Gtk.FileChooserDialog(
            title=_("Export Descendant View"),
            transient_for=self.uistate.window,
            action=Gtk.FileChooserAction.SAVE,
        )
        chooser.add_buttons(
            _("_Cancel"),
            Gtk.ResponseType.CANCEL,
            _("_Export"),
            Gtk.ResponseType.ACCEPT,
        )
        chooser.set_current_folder(config.get("paths.report-directory"))
        chooser.set_current_name(_("Descendants") + ".pdf")
        formats = {}
        for file_format, label in (
            ("pdf", _("PDF files")),
            ("png", _("PNG images")),
            ("svg", _("SVG images")),
        ):
            file_filter = Gtk.FileFilter()
            file_filter.set_name(label)
            file_filter.add_pattern("*." + file_format)
            file_filter.add_pattern("*." + file_format.upper())
            chooser.add_filter(file_filter)
            formats[file_filter] = file_format
        try:
            if chooser.run() != Gtk.ResponseType.ACCEPT:
                return
            file_format = formats[chooser.get_filter()]
            filename = output_filename(chooser.get_filename(), file_format)
            if (
                os.path.exists(filename)
                and not QuestionDialog2(
                    _("File already exists"),
                    _("Replace the existing file with the descendant tree?"),
                    _("_Replace"),
                    _("_Cancel"),
                    parent=chooser,
                ).run()
            ):
                return
            try:
                export_scene(snapshot, filename, file_format)
            except OverflowError:
                ErrorDialog(
                    _("The descendant tree is too large for PNG"),
                    _(
                        "Export as PDF or SVG instead, or reduce the tree "
                        "depth. PNG is limited to 32767 pixels per side "
                        "and 256 MiB of uncompressed image data."
                    ),
                    parent=chooser,
                )
            except ValueError:
                LOG.exception("Invalid descendant export geometry")
                ErrorDialog(
                    _("Could not export the descendant tree"),
                    _("The tree dimensions or output format are invalid."),
                    parent=chooser,
                )
            except (OSError, cairo.Error, MemoryError) as error:
                LOG.exception("Could not export the descendant tree")
                ErrorDialog(
                    _("Could not export the descendant tree"),
                    str(error),
                    parent=chooser,
                )
        finally:
            chooser.destroy()

    def printview(self, *_args):
        """Print the entire tree on one page using native GTK controls."""
        snapshot = self._output_snapshot()
        if snapshot is None:
            return
        operation = Gtk.PrintOperation()
        operation.set_job_name(_("Descendants"))
        operation.set_unit(Gtk.Unit.POINTS)
        operation.set_n_pages(1)
        operation.set_embed_page_setup(True)
        page_setup = self.print_page_setup
        if page_setup is None:
            page_setup = Gtk.PageSetup()
            if snapshot.width > snapshot.height:
                page_setup.set_orientation(Gtk.PageOrientation.LANDSCAPE)
        operation.set_default_page_setup(page_setup)
        if self.print_settings is not None:
            operation.set_print_settings(self.print_settings)
        render_errors = []

        def draw_page(print_operation, print_context, _page_number):
            try:
                draw_print_page(
                    snapshot,
                    print_context.get_cairo_context(),
                    print_context.get_width(),
                    print_context.get_height(),
                )
            except (cairo.Error, ValueError, MemoryError) as render_error:
                LOG.exception("Could not render the descendant print page")
                render_errors.append(render_error)
                print_operation.cancel()

        operation.connect("draw-page", draw_page)
        try:
            result = operation.run(
                Gtk.PrintOperationAction.PRINT_DIALOG, self.uistate.window
            )
            if render_errors:
                ErrorDialog(
                    _("Could not print the descendant tree"),
                    str(render_errors[0]),
                    parent=self.uistate.window,
                )
            elif result == Gtk.PrintOperationResult.ERROR:
                error = operation.get_error()
                ErrorDialog(
                    _("Could not print the descendant tree"),
                    (
                        str(error)
                        if error
                        else _("The printer could not complete the operation.")
                    ),
                    parent=self.uistate.window,
                )
            elif result == Gtk.PrintOperationResult.APPLY:
                self.print_settings = operation.get_print_settings()
                self.print_page_setup = operation.get_default_page_setup()
        except GLib.Error as error:
            LOG.exception("Could not print the descendant tree")
            ErrorDialog(
                _("Could not print the descendant tree"),
                str(error),
                parent=self.uistate.window,
            )

    def person_rebuild(self, _dummy=None):
        self.format_helper.clear_cache()
        self.format_helper.reload_symbols()
        self.dirty = True
        if self.active:
            self.build_tree()

    def change_db(self, db):
        self._change_db(db)
        self.format_helper.clear_cache()
        self.format_helper.reload_symbols()
        if self.active:
            self.build_tree()
        else:
            self.dirty = True

    def _connect_db_signals(self):
        self._add_db_signal("person-add", self.person_rebuild)
        self._add_db_signal("person-update", self.person_rebuild)
        self._add_db_signal("person-delete", self.person_rebuild)
        self._add_db_signal("person-rebuild", self.person_rebuild)
        self._add_db_signal("family-rebuild", self.person_rebuild)
        self._add_db_signal("event-rebuild", self.person_rebuild)
        self._add_db_signal("media-add", self.person_rebuild)
        self._add_db_signal("media-update", self.person_rebuild)
        self._add_db_signal("media-delete", self.person_rebuild)
        self._add_db_signal("media-rebuild", self.person_rebuild)
        self._add_db_signal("tag-add", self.person_rebuild)
        self._add_db_signal("tag-update", self.person_rebuild)
        self._add_db_signal("tag-delete", self.person_rebuild)
        self._add_db_signal("tag-rebuild", self.person_rebuild)
        self._add_db_signal("family-update", self.person_rebuild)
        self._add_db_signal("family-add", self.person_rebuild)
        self._add_db_signal("family-delete", self.person_rebuild)
        self._add_db_signal("event-add", self.person_rebuild)
        self._add_db_signal("event-update", self.person_rebuild)
        self._add_db_signal("event-delete", self.person_rebuild)

    def cb_update_tree_depth(self, _client, _cnxn_id, entry, _data):
        self.tree_depth = int(entry)
        self.goto_handle(self.get_active())

    def cb_update_tree_direction(self, _client, _cnxn_id, entry, _data):
        self.tree_direction = int(entry)
        self.goto_handle(self.get_active())

    def cb_update_tree_style(self, _client, _cnxn_id, entry, _data):
        style = int(entry)
        entering_compact = style == 1 and self.tree_style != 1
        self.tree_style = style
        if entering_compact and self.show_spouses:
            # The partner-setting notification rebuilds with the new style.
            self._config.set("interface.descendantview-show-spouses", False)
        else:
            self.goto_handle(self.get_active())

    def cb_update_show_images(self, _client, _cnxn_id, _entry, _data):
        self.box_factory.show_images = self._config.get(
            "interface.descendantview-show-images"
        )
        self.goto_handle(self.get_active())

    def cb_update_show_tags(self, _client, _cnxn_id, _entry, _data):
        self.box_factory.show_tags = self._config.get(
            "interface.descendantview-show-tags"
        )
        self.goto_handle(self.get_active())

    def cb_update_show_spouses(self, _client, _cnxn_id, _entry, _data):
        handle = self.get_active()
        self.show_spouses = self._config.get(
            "interface.descendantview-show-spouses"
        )
        self.goto_handle(handle)

    def cb_update_show_marriage_data(self, _client, _cnxn_id, _entry, _data):
        self.show_marriage_data = self._config.get(
            "interface.descendantview-show-marriage-data"
        )
        self.goto_handle(self.get_active())

    def cb_update_sort_children_partner(
        self, _client, _cnxn_id, _entry, _data
    ):
        self.sort_children_partner = self._config.get(
            "interface.descendantview-sort-children-partner"
        )
        self.goto_handle(self.get_active())

    def cb_update_show_parents(self, _client, _cnxn_id, _entry, _data):
        self.show_parents = self._config.get(
            "interface.descendantview-show-parents"
        )
        self.goto_handle(self.get_active())

    def cb_update_show_only_male_descendants(
        self, _client, _cnxn_id, _entry, _data
    ):
        self.show_only_male_descendants = self._config.get(
            "interface.descendantview-show-only-male-descendants"
        )
        self.goto_handle(self.get_active())

    def config_connect(self):
        self._config.connect(
            "interface.descendantview-tree-depth",
            self.cb_update_tree_depth,
        )
        self._config.connect(
            "interface.descendantview-tree-style",
            self.cb_update_tree_style,
        )
        self._config.connect(
            "interface.descendantview-tree-direction",
            self.cb_update_tree_direction,
        )
        self._config.connect(
            "interface.descendantview-show-images",
            self.cb_update_show_images,
        )
        self._config.connect(
            "interface.descendantview-show-tags",
            self.cb_update_show_tags,
        )
        self._config.connect(
            "interface.descendantview-show-spouses",
            self.cb_update_show_spouses,
        )
        self._config.connect(
            "interface.descendantview-sort-children-partner",
            self.cb_update_sort_children_partner,
        )
        self._config.connect(
            "interface.descendantview-show-marriage-data",
            self.cb_update_show_marriage_data,
        )
        self._config.connect(
            "interface.descendantview-show-parents",
            self.cb_update_show_parents,
        )
        self._config.connect(
            "interface.descendantview-show-only-male-descendants",
            self.cb_update_show_only_male_descendants,
        )

    def _get_configure_page_funcs(self):
        return [self.config_panel]

    def config_panel(self, configdialog):
        grid = Gtk.Grid()
        grid.set_border_width(12)
        grid.set_column_spacing(6)
        grid.set_row_spacing(6)

        configdialog.add_checkbox(
            grid,
            _("Show images"),
            0,
            "interface.descendantview-show-images",
        )
        configdialog.add_checkbox(
            grid,
            _("Show tags"),
            1,
            "interface.descendantview-show-tags",
        )
        partner_checkbox = configdialog.add_checkbox(
            grid,
            _("Show partner"),
            2,
            "interface.descendantview-show-spouses",
        )
        connection = self._config.connect(
            "interface.descendantview-show-spouses",
            lambda _client, _id, _entry, _data: partner_checkbox.set_active(
                self._config.get("interface.descendantview-show-spouses")
            ),
        )
        partner_checkbox.connect(
            "destroy", lambda _widget: self._config.disconnect(connection)
        )
        configdialog.add_checkbox(
            grid,
            _("Sort children/partner"),
            3,
            "interface.descendantview-sort-children-partner",
        )
        configdialog.add_checkbox(
            grid,
            _("Show marriage data"),
            4,
            "interface.descendantview-show-marriage-data",
        )
        configdialog.add_checkbox(
            grid,
            _("Show parents"),
            5,
            "interface.descendantview-show-parents",
        )
        configdialog.add_checkbox(
            grid,
            _("Show only male descendants"),
            6,
            "interface.descendantview-show-only-male-descendants",
            tooltip=_(
                "Hide female descendants and their branches. Descendants "
                "with unknown or other gender remain visible."
            ),
        )
        configdialog.add_combo(
            grid,
            _("Tree style"),
            7,
            "interface.descendantview-tree-style",
            ((0, _("Standard")), (1, _("Compact")), (2, _("Expanded"))),
        )
        configdialog.add_combo(
            grid,
            _("Tree direction"),
            8,
            "interface.descendantview-tree-direction",
            (
                (0, _("Vertical (↓)")),
                (1, _("Vertical (↑)")),
                (2, _("Horizontal (→)")),
                (3, _("Horizontal (←)")),
            ),
        )
        configdialog.add_slider(
            grid,
            _("Tree depth"),
            12,
            "interface.descendantview-tree-depth",
            (2, 12),
        )
        return _("Layout"), grid
