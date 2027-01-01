# Copyright (C) 2026 Jörg Keller
#
# This program is free software; you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation; either version 2 of the License, or
# (at your option) any later version.
#

"""Drawing area showing a descendant tree of person boxes."""

import math

import cairo
from gi.repository import Gdk
from gi.repository import GLib
from gi.repository import Gtk
from gi.repository import PangoCairo

from gramps.gui.utils import is_right_click

from descendant_layout import (
    MARGIN,
    PlacementKey,
    Rect,
    add_parent_generation,
    layout_descendant_tree,
    marriage_label_rects,
    orthogonal_routes,
    parent_placement_key,
    partner_placement_key,
    person_box_options,
    partnership_routes,
)
from hit_testing import PersonClickTracker, person_at, scroll_to_rect
from descendant_output import SceneSnapshot


class DescendantCanvas(Gtk.DrawingArea):
    """
    Draw descendant boxes and orthogonal relationship lines.

    ``on_person_clicked(handle)`` is called when a person box is clicked,
    ``on_person_menu(handle, event)`` when a person box is right-clicked.
    """

    def __init__(
        self,
        box_factory,
        on_person_clicked,
        on_person_menu=None,
        on_collapse_clicked=None,
    ):
        super().__init__()
        self.box_factory = box_factory
        self.on_person_clicked = on_person_clicked
        self.on_person_menu = on_person_menu
        self.on_collapse_clicked = on_collapse_clicked
        self.tree = None
        self.parent_families = []
        self.direction = None
        self.tree_style = 0
        self.nodes: dict[PlacementKey, Rect] = {}
        self.routes = []
        self.partner_routes = []
        self.boxes = {}
        self.placement_handles: dict[PlacementKey, str] = {}
        self.collapse_markers: dict[PlacementKey, str] = {}
        self.collapse_marker_layouts = {}
        self.show_spouses = True
        self.show_marriage_data = True
        self.marriage_layouts = {}
        self.marriage_labels: dict[tuple[str, str], Rect] = {}
        self._scroll_to_root = False
        self._layout_pending = False
        self._view_layout_pending = False
        self.scene_size = (0, 0)
        self._clicks = PersonClickTracker()
        self.add_events(
            Gdk.EventMask.BUTTON_PRESS_MASK | Gdk.EventMask.BUTTON_RELEASE_MASK
        )
        self.connect("button-press-event", self.cb_button_press)
        self.connect("button-release-event", self.cb_button_release)
        self.connect("draw", self.draw)

    def set_scene(
        self,
        tree,
        direction,
        show_spouses=True,
        show_marriage_data=True,
        scroll_to_root=False,
        parent_families=(),
        tree_style=0,
    ):
        """Set the tree to show; it is measured and laid out on next draw."""
        self.tree = tree
        self.parent_families = list(parent_families)
        self.direction = direction
        self.tree_style = tree_style
        self.show_spouses = show_spouses
        self.show_marriage_data = show_marriage_data and show_spouses
        self.nodes = {}
        self.routes = []
        self.partner_routes = []
        self.boxes = {}
        self.placement_handles = {}
        self.collapse_markers = {}
        self.collapse_marker_layouts = {}
        self.marriage_layouts = {}
        self.marriage_labels = {}
        self._scroll_to_root = scroll_to_root and tree is not None
        self._clicks.reset()
        self._layout_pending = tree is not None
        self._view_layout_pending = tree is not None
        self.scene_size = (0, 0)
        if tree is None:
            self.set_size_request(-1, -1)
        self.queue_draw()

    def _prepare(self, context):
        """Measure every person box with the drawing context, then lay out."""
        font_desc = self.get_style_context().get_font(Gtk.StateFlags.NORMAL)
        stack = [(self.tree, 0)]
        while stack:
            node, depth = stack.pop()
            stack.extend((child, depth + 1) for child in node.children)
            if node.collapse_marker_for is not None:
                self.collapse_markers[node.handle] = node.collapse_marker_for
                textlayout = PangoCairo.create_layout(context)
                textlayout.set_font_description(font_desc)
                textlayout.set_text("+%d" % node.collapsed_count, -1)
                self.collapse_marker_layouts[node.handle] = textlayout
                continue
            maxlines, allow_images = person_box_options(self.tree_style, depth)
            self.placement_handles[node.handle] = node.handle
            box = self.box_factory.create(
                context,
                font_desc,
                node.handle,
                maxlines=maxlines,
                allow_images=allow_images,
            )
            if box is not None:
                self.boxes[node.handle] = box
            if self.show_spouses:
                for family in node.families:
                    if family.partner_handle is None:
                        continue
                    key = partner_placement_key(node.handle, family.handle)
                    self.placement_handles[key] = family.partner_handle
                    box = self.box_factory.create(
                        context,
                        font_desc,
                        family.partner_handle,
                        maxlines=maxlines,
                        allow_images=allow_images,
                    )
                    if box is not None:
                        self.boxes[key] = box
                        if self.show_marriage_data:
                            textlayout = self.box_factory.create_marriage_date(
                                context, font_desc, family.handle
                            )
                            if textlayout is not None:
                                self.marriage_layouts[key] = textlayout
        for parent_family in self.parent_families:
            for handle in parent_family.parent_handles:
                key = parent_placement_key(parent_family.handle, handle)
                self.placement_handles[key] = handle
                box = self.box_factory.create(
                    context, font_desc, handle, simplified=True
                )
                if box is not None:
                    self.boxes[key] = box

        sizes = {key: box.size for key, box in self.boxes.items()}
        for key, textlayout in self.collapse_marker_layouts.items():
            width, height = textlayout.get_pixel_size()
            sizes[key] = (max(22, width + 12), max(22, height + 8))
        marriage_sizes = {
            handle: textlayout.get_pixel_size()
            for handle, textlayout in self.marriage_layouts.items()
        }
        self.nodes = layout_descendant_tree(
            self.tree,
            self.direction,
            sizes,
            self.show_spouses,
            marriage_sizes,
            tree_style=self.tree_style,
        )
        self.nodes, parent_partner_routes, parent_routes = (
            add_parent_generation(
                self.tree,
                self.nodes,
                self.parent_families,
                self.direction,
                sizes,
                tree_style=self.tree_style,
            )
        )
        if self.show_spouses:
            self.marriage_labels = marriage_label_rects(
                self.tree, self.nodes, self.direction, marriage_sizes
            )
            self.partner_routes = partnership_routes(
                self.tree,
                self.nodes,
                self.direction,
                self.marriage_labels,
            )
        self.routes = orthogonal_routes(
            self.tree,
            self.nodes,
            self.direction,
            self.show_spouses,
            self.marriage_labels,
        )
        self.partner_routes += parent_partner_routes
        self.routes += parent_routes
        rects = list(self.nodes.values()) + list(self.marriage_labels.values())
        right = max(x + w for x, _y, w, _h in rects)
        bottom = max(y + h for _x, y, _w, h in rects)
        for route in self.routes + self.partner_routes:
            for x1, y1, x2, y2 in route:
                right = max(right, x1 + 1, x2 + 1)
                bottom = max(bottom, y1 + 1, y2 + 1)
        self.scene_size = (
            math.ceil(right + MARGIN),
            math.ceil(bottom + MARGIN),
        )

    def _ensure_scene(self, context):
        if self._layout_pending:
            self._prepare(context)
            self._layout_pending = False

    def snapshot(self):
        """Record the entire scene without scrolling or resizing the widget."""
        if self.tree is None:
            raise ValueError("No descendant tree to render")
        surface = cairo.RecordingSurface(cairo.CONTENT_COLOR_ALPHA, None)
        context = cairo.Context(surface)
        self._ensure_scene(context)
        self._draw_scene(context)
        x, y, width, height = surface.ink_extents()
        left, top = min(0, math.floor(x)), min(0, math.floor(y))
        scene_width = max(self.scene_size[0], math.ceil(x + width + MARGIN))
        scene_height = max(self.scene_size[1], math.ceil(y + height + MARGIN))
        if left or top:
            normalized = cairo.RecordingSurface(
                cairo.CONTENT_COLOR_ALPHA, None
            )
            context = cairo.Context(normalized)
            context.set_source_surface(surface, -left, -top)
            context.paint()
            surface = normalized
        return SceneSnapshot(
            surface,
            scene_width - left,
            scene_height - top,
            PangoCairo.font_map_get_default().get_resolution(),
        )

    def _scroll_root_into_view(self):
        if self.tree is None:
            return False
        scrolled_window = self.get_ancestor(Gtk.ScrolledWindow)
        if scrolled_window is None:
            return False
        rects = [self.nodes[self.tree.handle]] + [
            rect
            for key, rect in self.nodes.items()
            if isinstance(key, tuple) and key[0] == "parents"
        ]
        left = min(x for x, _y, _w, _h in rects)
        top = min(y for _x, y, _w, _h in rects)
        right = max(x + w for x, _y, w, _h in rects)
        bottom = max(y + h for _x, y, _w, h in rects)
        scroll_to_rect(
            (left, top, right - left, bottom - top),
            scrolled_window.get_hadjustment(),
            scrolled_window.get_vadjustment(),
        )
        return False

    def cb_button_press(self, _widget, event):
        if event.type != Gdk.EventType.BUTTON_PRESS:
            return False
        handle = person_at(self.nodes, event.x, event.y)
        if is_right_click(event):
            self._clicks.reset()
            if (
                handle is None
                or handle in self.collapse_markers
                or self.on_person_menu is None
            ):
                return False
            self.on_person_menu(self.placement_handles[handle], event)
            return True
        self._clicks.press(event.button, handle)
        return False

    def cb_button_release(self, _widget, event):
        handle = self._clicks.release(
            event.button, person_at(self.nodes, event.x, event.y)
        )
        if handle is None:
            return False
        if handle in self.collapse_markers:
            if self.on_collapse_clicked is not None:
                self.on_collapse_clicked(self.collapse_markers[handle])
            return True
        self.on_person_clicked(self.placement_handles[handle])
        return True

    def draw(self, _widget, context):
        """Draw lines and person boxes in the PedigreeView box style."""
        self._ensure_scene(context)
        if self._view_layout_pending:
            self._view_layout_pending = False
            self.set_size_request(*self.scene_size)
            if self._scroll_to_root:
                self._scroll_to_root = False
                GLib.idle_add(self._scroll_root_into_view)
        self._draw_scene(context)
        return False

    def _draw_scene(self, context):
        """Draw prepared geometry, shared by screen and recorded output."""
        context.set_source_rgb(0, 0, 0)
        context.set_line_width(2)
        context.set_dash([2, 3])
        for route in self.partner_routes:
            for x1, y1, x2, y2 in route:
                context.move_to(x1, y1)
                context.line_to(x2, y2)
        context.stroke()

        context.set_dash([])
        for route in self.routes:
            for x1, y1, x2, y2 in route:
                context.move_to(x1, y1)
                context.line_to(x2, y2)
        context.stroke()

        for handle, rect in self.nodes.items():
            if handle in self.collapse_markers:
                self._draw_collapse_marker(
                    context, rect, self.collapse_marker_layouts[handle]
                )
                continue
            box = self.boxes.get(handle)
            if box is not None:
                box.draw(context, *rect)
        context.set_source_rgb(0, 0, 0)
        for handle, (x, y, _width, _height) in self.marriage_labels.items():
            context.move_to(x, y)
            PangoCairo.show_layout(context, self.marriage_layouts[handle])

    @staticmethod
    def _draw_collapse_marker(context, rect, textlayout):
        x, y, width, height = rect
        context.save()
        context.new_path()
        context.set_source_rgb(1, 1, 1)
        radius = min(width, height) / 2 - 1
        left, right = x + 1 + radius, x + width - 1 - radius
        top, bottom = y + 1 + radius, y + height - 1 - radius
        context.arc(right, top, radius, -math.pi / 2, 0)
        context.arc(right, bottom, radius, 0, math.pi / 2)
        context.arc(left, bottom, radius, math.pi / 2, math.pi)
        context.arc(left, top, radius, math.pi, 3 * math.pi / 2)
        context.close_path()
        context.fill_preserve()
        context.set_source_rgb(0, 0, 0)
        context.set_line_width(1)
        context.stroke()
        text_width, text_height = textlayout.get_pixel_size()
        context.move_to(
            x + (width - text_width) / 2, y + (height - text_height) / 2
        )
        PangoCairo.show_layout(context, textlayout)
        context.new_path()
        context.restore()
