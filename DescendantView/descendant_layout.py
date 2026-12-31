# Copyright (C) 2026 Jörg Keller
#
# This program is free software; you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation; either version 2 of the License, or
# (at your option) any later version.
#

"""Geometry of a descendant tree: box sizes, placement and line routes."""

from collections.abc import Iterable, Iterator
from typing import TypedDict

from descendant_tree import DescendantFamily, DescendantNode, ParentFamily

# Minimum person-box size of the PedigreeView person widget.
DEFAULT_BOX_SIZE = (120, 25)
# Space between generations, holding the connecting lines.
LEVEL_GAP = 40
# Space between neighboring boxes of the same generation.
SIBLING_GAP = 10
PARTNER_GAP = 2 * SIBLING_GAP
# Space between the children of different families of the same person.
FAMILY_GAP = 2 * PARTNER_GAP
PARTNER_LINE_OFFSET = 4
PARTNER_BRANCH_OFFSET = 10
MARRIAGE_PADDING = 6
MARGIN = 10

PlacementKey = str | tuple[str, str] | tuple[str, str, str]
Rect = tuple[int, int, int, int]
Segment = tuple[int, int, int, int]


class _ParentGroup(TypedDict, total=False):
    family: ParentFamily
    children: list[PlacementKey]
    boxes: list[Rect]
    extent: int
    target: float
    start: int
    keys: list[PlacementKey]


# Tree direction configuration values, as in the Pedigree view.
DIRECTIONS = {
    0: "vertical-down",
    1: "vertical-up",
    2: "horizontal-right",
    3: "horizontal-left",
}
DEFAULT_DIRECTION = "horizontal-right"


def direction_name(config_value: int) -> str:
    """Return the direction name for a tree-direction configuration value."""
    return DIRECTIONS.get(config_value, DEFAULT_DIRECTION)


def person_box_options(tree_style: int, depth: int) -> tuple[int, bool]:
    """Return the detail line count and photo eligibility for a generation."""
    if tree_style == 2:
        return 5, True
    if tree_style == 1:
        if depth <= 2:
            return 3, True
        if depth == 3:
            return 2, False
        return 1, False
    return 3, True


def style_sibling_gap(tree_style: int) -> int:
    """Return the base gap; partner and family gaps are its multiples."""
    if tree_style == 1:
        return SIBLING_GAP // 2
    if tree_style == 2:
        return 2 * SIBLING_GAP
    return SIBLING_GAP


def _box_size(
    sizes: dict[PlacementKey, tuple[int, int]],
    handle: str,
    placement: PlacementKey,
) -> tuple[int, int]:
    return sizes.get(placement, sizes.get(handle, DEFAULT_BOX_SIZE))


def pedigree_person_box_size(
    text_width: int,
    text_height: int,
    image_width: int = 0,
    image_height: int = 0,
) -> tuple[int, int]:
    """Return PedigreeView-compatible minimum person-box dimensions."""
    width = max(120, text_width + 12 + image_width)
    height = max(25, text_height + 11)
    if image_height:
        height = max(height, image_height + 4)
    return width, height


def layout_descendant_tree(
    tree: DescendantNode,
    direction: str,
    sizes: dict[PlacementKey, tuple[int, int]] | None = None,
    show_spouses: bool = False,
    marriage_sizes: dict[tuple[str, str], tuple[int, int]] | None = None,
    tree_style: int = 0,
) -> dict[PlacementKey, Rect]:
    """
    Assign person-box rectangles ``(x, y, width, height)`` for a direction.

    Generations are placed in columns (horizontal) or rows (vertical) sized
    to their widest/tallest box.  Siblings are stacked with a compact gap and
    each parent is centered on its children.
    """
    sizes = sizes or {}
    if show_spouses:
        return _layout_with_spouses(
            tree, direction, sizes, marriage_sizes or {}, tree_style
        )

    horizontal = direction in ("horizontal-right", "horizontal-left")
    sibling_gap = style_sibling_gap(tree_style)

    def extents(handle: str) -> tuple[int, int]:
        # (extent along the generation axis, extent along the sibling axis)
        width, height = sizes.get(handle, DEFAULT_BOX_SIZE)
        return (width, height) if horizontal else (height, width)

    generation_extent: dict[int, int] = {}

    def collect(node: DescendantNode, depth: int) -> None:
        generation_extent[depth] = max(
            generation_extent.get(depth, 0), extents(node.handle)[0]
        )
        for child in node.children:
            collect(child, depth + 1)

    collect(tree, 0)
    generation_pos = {}
    pos = MARGIN
    for level, level_extent in sorted(generation_extent.items()):
        generation_pos[level] = pos
        pos += level_extent + LEVEL_GAP

    depth_of: dict[str, int] = {}
    along: dict[str, int] = {}
    next_free: dict[int, int] = {}

    def shift(node: DescendantNode, delta: int, depths: set[int]) -> None:
        along[node.handle] += delta
        depths.add(depth_of[node.handle])
        for child in node.children:
            shift(child, delta, depths)

    def place(node: DescendantNode, depth: int) -> None:
        depth_of[node.handle] = depth
        extent = extents(node.handle)[1]
        free = next_free.get(depth, MARGIN)
        if node.children:
            for child in node.children:
                place(child, depth + 1)
            first = node.children[0].handle
            last = node.children[-1].handle
            center = (
                along[first]
                + extents(first)[1] / 2
                + along[last]
                + extents(last)[1] / 2
            ) / 2
            start = round(center - extent / 2)
            if start < free:
                # keep the parent centered by moving its whole subtree
                depths: set[int] = set()
                for child in node.children:
                    shift(child, free - start, depths)
                for child_depth in depths:
                    next_free[child_depth] += free - start
                start = free
        else:
            start = free
        along[node.handle] = start
        next_free[depth] = start + extent + sibling_gap

    place(tree, 0)

    nodes: dict[PlacementKey, Rect] = {}
    for node_handle, sibling_start in along.items():
        box_width, box_height = sizes.get(node_handle, DEFAULT_BOX_SIZE)
        depth_start = generation_pos[depth_of[node_handle]]
        if horizontal:
            nodes[node_handle] = (
                depth_start,
                sibling_start,
                box_width,
                box_height,
            )
        else:
            nodes[node_handle] = (
                sibling_start,
                depth_start,
                box_width,
                box_height,
            )

    if direction == "horizontal-left":
        total = max(x + w for x, _y, w, _h in nodes.values()) + MARGIN
        nodes = {
            h: (total - x - w, y, w, hh) for h, (x, y, w, hh) in nodes.items()
        }
    elif direction == "vertical-up":
        total = max(y + hh for _x, y, _w, hh in nodes.values()) + MARGIN
        nodes = {
            h: (x, total - y - hh, w, hh) for h, (x, y, w, hh) in nodes.items()
        }

    return nodes


def partner_placement_key(
    parent_handle: str, family_handle: str
) -> tuple[str, str]:
    """Return the parent-specific layout key for a family partner."""
    return parent_handle, family_handle


def _layout_with_spouses(
    tree: DescendantNode,
    direction: str,
    sizes: dict[PlacementKey, tuple[int, int]],
    marriage_sizes: dict[tuple[str, str], tuple[int, int]],
    tree_style: int,
) -> dict[PlacementKey, Rect]:
    """Lay out people and their partners as same-generation sibling groups."""
    horizontal = direction in ("horizontal-right", "horizontal-left")
    sibling_gap = style_sibling_gap(tree_style)
    base_partner_gap = 2 * sibling_gap
    family_gap = 2 * base_partner_gap

    def box_extents(handle: str, key: PlacementKey) -> tuple[int, int]:
        width, height = _box_size(sizes, handle, key)
        return (width, height) if horizontal else (height, width)

    def group_placements(node):
        return [(node.handle, node.handle)] + [
            (
                partner_placement_key(node.handle, family.handle),
                family.partner_handle,
            )
            for family in node.families
            if family.partner_handle is not None
        ]

    def partner_gap(node, family):
        label_size = marriage_sizes.get(
            partner_placement_key(node.handle, family.handle)
        )
        if label_size is None:
            return base_partner_gap
        return max(
            base_partner_gap,
            label_size[1 if horizontal else 0] + 2 * MARRIAGE_PADDING,
        )

    def group_extent(node):
        boxes = [
            box_extents(handle, key) for key, handle in group_placements(node)
        ]
        families = [
            family
            for family in node.families
            if family.partner_handle is not None
        ]
        labels = [
            marriage_sizes[partner_placement_key(node.handle, family.handle)][
                0 if horizontal else 1
            ]
            for family in families
            if partner_placement_key(node.handle, family.handle)
            in marriage_sizes
        ]
        generation = max(extent[0] for extent in boxes)
        if labels:
            offset = (
                PARTNER_LINE_OFFSET * len(families) if len(families) > 1 else 0
            )
            generation = max(
                generation,
                2 * (max(labels) + MARRIAGE_PADDING + offset + 1),
            )
        return (
            generation,
            sum(extent[1] for extent in boxes)
            + sum(partner_gap(node, family) for family in families),
        )

    generation_extent = {}

    def collect(node, depth):
        extent = group_extent(node)
        generation_extent[depth] = max(
            generation_extent.get(depth, 0), extent[0]
        )
        for child in node.children:
            collect(child, depth + 1)

    collect(tree, 0)
    generation_pos = {}
    generation_cursor = MARGIN
    for level, level_extent in sorted(generation_extent.items()):
        generation_pos[level] = generation_cursor
        generation_cursor += level_extent + LEVEL_GAP

    depth_of = {}
    along = {}
    span = {}
    member_offsets = {}
    next_free = {}
    previous_family = {}
    previous_parent = {}
    previous_has_partner = {}

    def shift(node, delta, depths):
        along[node.handle] += delta
        depths.add(depth_of[node.handle])
        for child in node.children:
            shift(child, delta, depths)

    def shift_all(nodes_to_shift, delta):
        depths = set()
        for child in nodes_to_shift:
            shift(child, delta, depths)
        for child_depth in depths:
            next_free[child_depth] += delta

    def members(
        node: DescendantNode,
    ) -> list[tuple[DescendantFamily | None, int, int]]:
        """Return ``(family or None, extent, gap before)`` per group box."""
        result: list[tuple[DescendantFamily | None, int, int]] = [
            (None, box_extents(node.handle, node.handle)[1], 0)
        ]
        for family in node.families:
            if family.partner_handle is not None:
                result.append(
                    (
                        family,
                        box_extents(
                            family.partner_handle,
                            partner_placement_key(node.handle, family.handle),
                        )[1],
                        partner_gap(node, family),
                    )
                )
        return result

    def stacked_offsets(node):
        offsets, pos = [], 0
        for _family, extent, gap in members(node):
            pos += gap
            offsets.append(pos)
            pos += extent
        return offsets, pos

    def ordered_families(node):
        """Families without a partner, anchored at the person, come first."""
        return [f for f in node.families if f.partner_handle is None] + [
            f for f in node.families if f.partner_handle is not None
        ]

    def block(children):
        first, last = children[0], children[-1]
        return along[first.handle], along[last.handle] + span[last.handle]

    def spread_members(node):
        """
        Center each partner, and the person for families without a partner,
        on its own children block; push later blocks on collisions.

        Return the members' absolute positions.
        """
        group = members(node)
        anchored = {}
        person_children = [
            child
            for family in ordered_families(node)
            if family.partner_handle is None
            for child in family.children
        ]
        if person_children:
            anchored[0] = person_children
        for index, (family, _extent, _gap) in enumerate(group):
            if family is not None and family.children:
                anchored[index] = family.children
        later = {
            index: [
                child
                for other, children in anchored.items()
                if other >= index
                for child in children
            ]
            for index in anchored
        }

        def desired(member_index):
            low, high = block(anchored[member_index])
            return round((low + high - group[member_index][1]) / 2)

        positions = [0] * len(group)
        has_end = 0 in anchored
        end = 0
        if has_end:
            positions[0] = desired(0)
            end = positions[0] + group[0][1]
        for index in range(1, len(group)):
            _family, extent, gap = group[index]
            lower = end + gap
            if index in anchored:
                position = desired(index)
                if has_end and position < lower:
                    shift_all(later[index], lower - position)
                    position = lower
            else:
                position = lower if has_end else 0
            positions[index] = position
            end = position + extent
            has_end = True
        if 0 not in anchored:
            positions[0] = positions[1] - group[1][2] - group[0][1]
        return positions

    def place(node, depth, family=None, parent=None):
        depth_of[node.handle] = depth
        has_partner = len(group_placements(node)) > 1
        if depth in next_free:
            if (
                previous_family[depth] is not family
                and previous_parent[depth] is parent
            ):
                gap = family_gap
            elif (
                has_partner
                or previous_has_partner[depth]
                or previous_family[depth] is not family
            ):
                gap = base_partner_gap
            else:
                gap = sibling_gap
            free = next_free[depth] + gap
        else:
            free = MARGIN
        placed = []
        for child_family in ordered_families(node):
            for child in child_family.children:
                place(child, depth + 1, child_family, node)
                placed.append(child)
        offsets, extent = stacked_offsets(node)
        if sum(1 for f in node.families if f.children) > 1:
            positions = spread_members(node)
            start = positions[0]
            offsets = [position - start for position in positions]
            extent = offsets[-1] + members(node)[-1][1]
        elif placed:
            low, high = block(placed)
            start = round((low + high - extent) / 2)
        else:
            start = free
        if start < free:
            shift_all(placed, free - start)
            start = free
        along[node.handle] = start
        span[node.handle] = extent
        member_offsets[node.handle] = offsets
        next_free[depth] = start + extent
        previous_family[depth] = family
        previous_parent[depth] = parent
        previous_has_partner[depth] = has_partner

    place(tree, 0)

    nodes: dict[PlacementKey, Rect] = {}
    for display_node in _walk(tree):
        level = depth_of[display_node.handle]
        group_start = along[display_node.handle]
        depth_start = generation_pos[level]
        placements = group_placements(display_node)
        shared_width = max(
            _box_size(sizes, handle, placement)[0]
            for placement, handle in placements
        )
        for (placement, handle), member_offset in zip(
            placements, member_offsets[display_node.handle], strict=False
        ):
            sibling_pos = group_start + member_offset
            box_width, box_height = _box_size(sizes, handle, placement)
            if horizontal:
                box_width = shared_width
                x = (
                    depth_start
                    + generation_extent[level] // 2
                    - box_width // 2
                )
                nodes[placement] = (x, sibling_pos, box_width, box_height)
            else:
                y = (
                    depth_start
                    + generation_extent[level] // 2
                    - box_height // 2
                )
                nodes[placement] = (sibling_pos, y, box_width, box_height)

    if direction == "horizontal-left":
        total = max(x + w for x, _y, w, _h in nodes.values()) + MARGIN
        nodes = {
            h: (total - x - w, y, w, hh) for h, (x, y, w, hh) in nodes.items()
        }
    elif direction == "vertical-up":
        total = max(y + hh for _x, y, _w, hh in nodes.values()) + MARGIN
        nodes = {
            h: (x, total - y - hh, w, hh) for h, (x, y, w, hh) in nodes.items()
        }
        for display_node in _walk(tree):
            level = depth_of[display_node.handle]
            center = (
                total - generation_pos[level] - generation_extent[level] // 2
            )
            member_keys = [display_node.handle] + [
                partner_placement_key(display_node.handle, family.handle)
                for family in display_node.families
                if family.partner_handle is not None
            ]
            for placement in member_keys:
                x, y, box_width, box_height = nodes[placement]
                nodes[placement] = (
                    x,
                    center - box_height // 2,
                    box_width,
                    box_height,
                )
    return nodes


def _walk(tree: DescendantNode) -> Iterator[DescendantNode]:
    stack = [tree]
    while stack:
        node = stack.pop()
        yield node
        stack.extend(reversed(node.children))


def orthogonal_routes(
    tree: DescendantNode,
    nodes: dict[PlacementKey, Rect],
    direction: str,
    show_spouses: bool = False,
    marriage_labels: dict[tuple[str, str], Rect] | None = None,
) -> list[list[tuple[int, int, int, int]]]:
    """Build only horizontal and vertical line segments between person boxes."""
    if show_spouses:
        return _family_routes(tree, nodes, direction, marriage_labels or {})

    routes = []

    def visit(node: DescendantNode) -> None:
        if not node.children:
            return
        px, py, pw, ph = nodes[node.handle]
        child_rects = [nodes[child.handle] for child in node.children]

        if direction in ("horizontal-right", "horizontal-left"):
            parent_y = py + ph // 2
            centers = [y + h // 2 for _x, y, _w, h in child_rects]
            if direction == "horizontal-right":
                parent_x = px + pw
                bus_x = (
                    min(x for x, _y, _w, _h in child_rects) - LEVEL_GAP // 2
                )
                ends = [x for x, _y, _w, _h in child_rects]
            else:
                parent_x = px
                bus_x = (
                    max(x + w for x, _y, w, _h in child_rects) + LEVEL_GAP // 2
                )
                ends = [x + w for x, _y, w, _h in child_rects]
            route = [
                (parent_x, parent_y, bus_x, parent_y),
                (
                    bus_x,
                    min([*centers, parent_y]),
                    bus_x,
                    max([*centers, parent_y]),
                ),
            ]
            route += [
                (bus_x, cy, end, cy)
                for cy, end in zip(centers, ends, strict=False)
            ]
        else:
            parent_x = px + pw // 2
            centers = [x + w // 2 for x, _y, w, _h in child_rects]
            if direction == "vertical-down":
                parent_y = py + ph
                bus_y = (
                    min(y for _x, y, _w, _h in child_rects) - LEVEL_GAP // 2
                )
                ends = [y for _x, y, _w, _h in child_rects]
            else:
                parent_y = py
                bus_y = (
                    max(y + h for _x, y, _w, h in child_rects) + LEVEL_GAP // 2
                )
                ends = [y + h for _x, y, _w, h in child_rects]
            route = [
                (parent_x, parent_y, parent_x, bus_y),
                (
                    min([*centers, parent_x]),
                    bus_y,
                    max([*centers, parent_x]),
                    bus_y,
                ),
            ]
            route += [
                (cx, bus_y, cx, end)
                for cx, end in zip(centers, ends, strict=False)
            ]

        routes.append(route)
        for child in node.children:
            visit(child)

    visit(tree)
    return routes


def partnership_routes(tree, nodes, direction, marriage_labels=None):
    """Build dotted orthogonal routes joining each displayed partner pair."""
    routes = []
    for node in _walk(tree):
        for family in node.families:
            connector = _partner_connector(node, family, nodes, direction)
            if connector is not None:
                route = connector[0]
                if marriage_labels:
                    route = [
                        segment
                        for original in route
                        for segment in _clip_segment_at_rects(
                            original, marriage_labels.values()
                        )
                    ]
                routes.append(route)
    return routes


def _clip_segment_at_rects(
    segment: Segment, rects: Iterable[Rect]
) -> list[Segment]:
    """Split an orthogonal line segment where it passes behind labels."""
    x1, y1, x2, y2 = segment
    vertical = x1 == x2
    intervals: list[tuple[int, int]] = []
    for x, y, width, height in rects:
        if vertical and x < x1 < x + width:
            start, end = sorted((y1, y2))
            low, high = max(start, y), min(end, y + height)
        elif not vertical and y1 == y2 and y < y1 < y + height:
            start, end = sorted((x1, x2))
            low, high = max(start, x), min(end, x + width)
        else:
            continue
        if low < high:
            intervals.append((low, high))
    if not intervals:
        return [segment]

    intervals.sort()
    merged: list[tuple[int, int]] = []
    for low, high in intervals:
        if merged and low <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], high))
        else:
            merged.append((low, high))

    start: int
    end: int
    start, end = sorted((y1, y2) if vertical else (x1, x2))
    pieces: list[Segment] = []
    cursor = start
    for low, high in merged:
        if cursor < low:
            pieces.append(
                (x1, cursor, x1, low) if vertical else (cursor, y1, low, y1)
            )
        cursor = max(cursor, high)
    if cursor < end:
        pieces.append(
            (x1, cursor, x1, end) if vertical else (cursor, y1, end, y1)
        )
    reverse = y1 > y2 if vertical else x1 > x2
    if reverse:
        if vertical:
            pieces = [(x1, high, x1, low) for x1, low, _x2, high in pieces]
        else:
            pieces = [(high, y1, low, y1) for low, y1, high, _y2 in pieces]
    return pieces


def marriage_label_rects(
    tree: DescendantNode,
    nodes: dict[PlacementKey, Rect],
    direction: str,
    marriage_sizes: dict[tuple[str, str], tuple[int, int]],
) -> dict[tuple[str, str], Rect]:
    """Place dates beside their dotted partner line, near the partner."""
    horizontal = direction in ("horizontal-right", "horizontal-left")
    forward = direction in ("horizontal-right", "vertical-down")
    labels = {}
    for node in _walk(tree):
        person = nodes.get(node.handle)
        if person is None:
            continue
        partners = [
            family
            for family in node.families
            if partner_placement_key(node.handle, family.handle) in nodes
        ]
        if not partners:
            continue
        axis = 0 if horizontal else 1
        line = person[axis] + person[axis + 2] // 2
        previous = person
        for partner_index, family in enumerate(partners):
            key = partner_placement_key(node.handle, family.handle)
            partner = nodes[key]
            size = marriage_sizes.get(key)
            if size is not None:
                width, height = size
                if len(partners) > 1:
                    line = (
                        person[axis]
                        + person[axis + 2] // 2
                        + PARTNER_LINE_OFFSET * (partner_index + 1)
                    )
                    px, py, _pw, _ph = partner
                    if horizontal:
                        x = (
                            line - MARRIAGE_PADDING - width
                            if forward
                            else line + MARRIAGE_PADDING
                        )
                        y = py - MARRIAGE_PADDING - height
                    else:
                        x = px - MARRIAGE_PADDING - width
                        y = (
                            line - MARRIAGE_PADDING - height
                            if forward
                            else line + MARRIAGE_PADDING
                        )
                elif horizontal:
                    x = (
                        line - MARRIAGE_PADDING - width
                        if forward
                        else line + MARRIAGE_PADDING
                    )
                    y = (previous[1] + previous[3] + partner[1] - height) // 2
                else:
                    x = (previous[0] + previous[2] + partner[0] - width) // 2
                    y = (
                        line - MARRIAGE_PADDING - height
                        if forward
                        else line + MARRIAGE_PADDING
                    )
                labels[key] = (x, y, width, height)
            previous = partner
    return labels


def _partner_connector(node, family, nodes, direction):
    """Return a dotted route and its child-branch origin, or None."""
    person = nodes.get(node.handle)
    partner = nodes.get(partner_placement_key(node.handle, family.handle))
    if person is None or partner is None:
        return None

    horizontal = direction in ("horizontal-right", "horizontal-left")

    def axes(rect):
        x, y, w, h = rect
        return (x, y, w, h) if horizontal else (y, x, h, w)

    def point(generation_position, sibling):
        return (
            (generation_position, sibling)
            if horizontal
            else (sibling, generation_position)
        )

    partners = [
        nodes[partner_placement_key(node.handle, item.handle)]
        for item in node.families
        if partner_placement_key(node.handle, item.handle) in nodes
    ]
    partner_index = next(
        index
        for index, item in enumerate(
            family
            for family in node.families
            if family.partner_handle is not None
        )
        if item.handle == family.handle
    )
    pg, ps, pw, ph = axes(person)
    _sg, ss, _sw, sh = axes(partner)
    offset = (
        PARTNER_LINE_OFFSET * (partner_index + 1) if len(partners) > 1 else 0
    )
    person_generation_center = pg + pw // 2
    person_sibling_center = ps + ph // 2
    partner_sibling_center = ss + sh // 2
    connector_center = (ps + ph + ss) // 2
    previous = person if partner_index == 0 else partners[partner_index - 1]
    _g, previous_sibling, _w, previous_extent = axes(previous)
    branch_offset = min(
        PARTNER_BRANCH_OFFSET,
        (ss - previous_sibling - previous_extent) // 2,
    )
    generation = person_generation_center + offset
    origin = point(
        generation,
        (ss - branch_offset if len(partners) > 1 else connector_center),
    )
    route = [
        (
            *point(generation, person_sibling_center),
            *point(generation, partner_sibling_center),
        )
    ]
    return route, origin


def _family_routes(
    tree: DescendantNode,
    nodes: dict[PlacementKey, Rect],
    direction: str,
    marriage_labels: dict[tuple[str, str], Rect],
) -> list[list[Segment]]:
    routes = []
    horizontal = direction in ("horizontal-right", "horizontal-left")
    generation_bounds: dict[int, list[Rect]] = {}
    depths = {tree.handle: 0}
    for node in _walk(tree):
        depth = depths[node.handle]
        bounds = generation_bounds.setdefault(depth, [])
        bounds.append(nodes[node.handle])
        for family in node.families:
            key = partner_placement_key(node.handle, family.handle)
            if key in nodes:
                bounds.append(nodes[key])
            if key in marriage_labels:
                bounds.append(marriage_labels[key])
        for child in node.children:
            depths[child.handle] = depth + 1

    for node in _walk(tree):
        person = nodes.get(node.handle)
        if person is None:
            continue
        px, py, pw, ph = person
        child_bounds = generation_bounds.get(depths[node.handle] + 1, [])
        for family in node.families:
            if not family.children:
                continue
            child_rects = [
                nodes[child.handle]
                for child in family.children
                if child.handle in nodes
            ]
            if not child_rects:
                continue
            connector = _partner_connector(node, family, nodes, direction)
            family_origin = connector[1] if connector else None

            if horizontal:
                if direction == "horizontal-right":
                    bus_x = (
                        min(x for x, _y, _w, _h in child_bounds)
                        - LEVEL_GAP // 2
                    )
                    ends = [x for x, _y, _w, _h in child_rects]
                    start = (px + pw, py + ph // 2)
                else:
                    bus_x = (
                        max(x + w for x, _y, w, _h in child_bounds)
                        + LEVEL_GAP // 2
                    )
                    ends = [x + w for x, _y, w, _h in child_rects]
                    start = (px, py + ph // 2)
                parent_x, start_y = family_origin if family_origin else start
                centers = [y + h // 2 for _x, y, _w, h in child_rects]
                if len(child_rects) == 1:
                    end_x, end_y = ends[0], centers[0]
                    routes.append(
                        [
                            (parent_x, start_y, bus_x, start_y),
                            (bus_x, start_y, bus_x, end_y),
                            (bus_x, end_y, end_x, end_y),
                        ]
                    )
                    continue
                route = [
                    (parent_x, start_y, bus_x, start_y),
                    (
                        bus_x,
                        min([*centers, start_y]),
                        bus_x,
                        max([*centers, start_y]),
                    ),
                ]
                route += [
                    (bus_x, center, end, center)
                    for center, end in zip(centers, ends, strict=False)
                ]
            else:
                if direction == "vertical-down":
                    bus_y = (
                        min(y for _x, y, _w, _h in child_bounds)
                        - LEVEL_GAP // 2
                    )
                    ends = [y for _x, y, _w, h in child_rects]
                    start = (px + pw // 2, py + ph)
                else:
                    bus_y = (
                        max(y + h for _x, y, _w, h in child_bounds)
                        + LEVEL_GAP // 2
                    )
                    ends = [y + h for _x, y, _w, h in child_rects]
                    start = (px + pw // 2, py)
                center_x, parent_y = family_origin if family_origin else start
                centers = [x + w // 2 for x, _y, w, _h in child_rects]
                if len(child_rects) == 1:
                    end_x, end_y = centers[0], ends[0]
                    routes.append(
                        [
                            (center_x, parent_y, center_x, bus_y),
                            (center_x, bus_y, end_x, bus_y),
                            (end_x, bus_y, end_x, end_y),
                        ]
                    )
                    continue
                route = [
                    (center_x, parent_y, center_x, bus_y),
                    (
                        min([*centers, center_x]),
                        bus_y,
                        max([*centers, center_x]),
                        bus_y,
                    ),
                ]
                route += [
                    (center, bus_y, center, end)
                    for center, end in zip(centers, ends, strict=False)
                ]
            routes.append(route)
    return routes


def parent_placement_key(
    family_handle: str, parent_handle: str
) -> tuple[str, str, str]:
    """Return the layout key of a parent shown in generation -1."""
    return "parents", family_handle, parent_handle


def add_parent_generation(
    tree: DescendantNode,
    nodes: dict[PlacementKey, Rect],
    parent_families: Iterable[ParentFamily],
    direction: str,
    sizes: dict[PlacementKey, tuple[int, int]] | None = None,
    tree_style: int = 0,
) -> tuple[dict[PlacementKey, Rect], list[list[Segment]], list[list[Segment]]]:
    """
    Place the root's and displayed partners' parents as generation -1.

    Return ``(nodes, partner_routes, child_routes)``; existing boxes are
    shifted as needed so the new generation precedes the root's.
    """
    sizes = sizes or {}
    horizontal = direction in ("horizontal-right", "horizontal-left")
    forward = direction in ("horizontal-right", "vertical-down")
    partner_gap = 2 * style_sibling_gap(tree_style)

    def to_axes(rect: Rect) -> Rect:
        x, y, box_width, box_height = rect
        return (
            (x, box_width, y, box_height)
            if horizontal
            else (y, box_height, x, box_width)
        )

    def from_axes(
        generation: int, g_extent: int, sibling: int, s_extent: int
    ) -> Rect:
        if horizontal:
            return generation, sibling, g_extent, s_extent
        return sibling, generation, s_extent, g_extent

    def point(generation: int, sibling: int) -> tuple[int, int]:
        return (generation, sibling) if horizontal else (sibling, generation)

    child_keys: dict[str, PlacementKey] = {tree.handle: tree.handle}
    for family in tree.families:
        key = partner_placement_key(tree.handle, family.handle)
        if family.partner_handle is not None and key in nodes:
            child_keys.setdefault(family.partner_handle, key)

    groups: list[_ParentGroup] = []
    for parent_family in parent_families:
        children = [
            child_keys[handle]
            for handle in parent_family.child_handles
            if handle in child_keys
        ]
        if not children:
            continue
        boxes: list[Rect] = []
        for handle in parent_family.parent_handles:
            width, height = _box_size(
                sizes,
                handle,
                parent_placement_key(parent_family.handle, handle),
            )
            boxes.append(to_axes((0, 0, width, height)))
        if horizontal:
            shared = max(box[1] for box in boxes)
            boxes = [(0, shared, 0, box[3]) for box in boxes]
        child_rects = [to_axes(nodes[key]) for key in children]
        low = min(rect[2] for rect in child_rects)
        high = max(rect[2] + rect[3] for rect in child_rects)
        extent = sum(box[3] for box in boxes) + partner_gap * (len(boxes) - 1)
        groups.append(
            {
                "family": parent_family,
                "children": children,
                "boxes": boxes,
                "extent": extent,
                "target": (low + high) / 2 - extent / 2,
            }
        )
    if not groups:
        return nodes, [], []

    # Center each couple on its children, spreading overlapping couples
    # symmetrically around their common target.
    groups.sort(key=lambda entry: entry["target"])
    clusters: list[tuple[list[_ParentGroup], float]] = []
    for group in groups:
        clusters.append(([group], group["target"]))
        while len(clusters) > 1:
            previous, current = clusters[-2], clusters[-1]
            previous_end = previous[1] + sum(
                item["extent"] + partner_gap for item in previous[0]
            )
            if previous_end <= current[1]:
                break
            items = previous[0] + current[0]
            offsets, offset = [], 0
            for item in items:
                offsets.append(offset)
                offset += item["extent"] + partner_gap
            start = sum(
                item["target"] - item_offset
                for item, item_offset in zip(items, offsets, strict=False)
            ) / len(items)
            clusters[-2:] = [(items, start)]
    for items, start in clusters:
        position = round(start)
        for item in items:
            item["start"] = position
            position += item["extent"] + partner_gap

    generation_extent = max(
        box[1] for group in groups for box in group["boxes"]
    )
    root_generation = [
        to_axes(nodes[key]) for key in dict.fromkeys(child_keys.values())
    ]
    generation_start = min(rect[0] for rect in root_generation)
    generation_end = max(rect[0] + rect[1] for rect in root_generation)
    if forward:
        shift = max(
            0, MARGIN + generation_extent + LEVEL_GAP - generation_start
        )
        generation_start += shift
        generation_end += shift
        column = generation_start - LEVEL_GAP - generation_extent
        gap = (column + generation_extent, generation_start)
    else:
        shift = 0
        column = generation_end + LEVEL_GAP
        gap = (generation_end, column)

    placed: dict[PlacementKey, Rect] = {}
    for key, rect in nodes.items():
        g, gw, s, sw = to_axes(rect)
        placed[key] = (g + shift, gw, s, sw)
    for group in groups:
        position = group["start"]
        group["keys"] = []
        for handle, box in zip(
            group["family"].parent_handles, group["boxes"], strict=False
        ):
            key = parent_placement_key(group["family"].handle, handle)
            placed[key] = (
                column + (generation_extent - box[1]) // 2,
                box[1],
                position,
                box[3],
            )
            group["keys"].append(key)
            position += box[3] + partner_gap

    sibling_shift = max(0, MARGIN - min(rect[2] for rect in placed.values()))
    placed = {
        key: (g, gw, s + sibling_shift, sw)
        for key, (g, gw, s, sw) in placed.items()
    }

    center = column + generation_extent // 2
    partner_routes = []
    branches = []
    for group in groups:
        parents = [placed[key] for key in group["keys"]]
        origin: tuple[int, int]
        if len(parents) > 1:
            partner_routes.append(
                [
                    (
                        *point(center, parents[0][2] + parents[0][3] // 2),
                        *point(center, parents[-1][2] + parents[-1][3] // 2),
                    )
                ]
            )
            origin = (
                center,
                (parents[0][2] + parents[0][3] + parents[1][2]) // 2,
            )
        else:
            g, gw, s, sw = parents[0]
            origin = (g + gw if forward else g, s + sw // 2)
        ends: list[tuple[int, int]] = []
        for key in group["children"]:
            g, gw, s, sw = placed[key]
            ends.append((g if forward else g + gw, s + sw // 2))
        span = max(end[1] for end in [*ends, origin]) - min(
            end[1] for end in [*ends, origin]
        )
        branches.append((span, origin, ends))

    # Longer branches turn closer to the children, so branches do not cross.
    bent = sorted(
        (branch for branch in branches if branch[0] > 0),
        key=lambda branch: branch[0],
    )
    child_routes = []
    for index, (_span, origin, ends) in enumerate(bent):
        step = (gap[1] - gap[0]) * (index + 1) // (len(bent) + 1)
        bus = gap[0] + step if forward else gap[1] - step
        siblings = [end[1] for end in ends] + [origin[1]]
        route = [
            (*point(origin[0], origin[1]), *point(bus, origin[1])),
            (*point(bus, min(siblings)), *point(bus, max(siblings))),
        ]
        route += [(*point(bus, s), *point(g, s)) for g, s in ends]
        child_routes.append(route)
    for span, origin, ends in branches:
        if span == 0:
            child_routes.append(
                [(*point(*origin), *point(g, s)) for g, s in ends]
            )

    return (
        {key: from_axes(*rect) for key, rect in placed.items()},
        partner_routes,
        child_routes,
    )
