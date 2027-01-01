# Copyright (C) 2026 Jörg Keller
#
# This program is free software; you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation; either version 2 of the License, or
# (at your option) any later version.
#

"""Traversal of a person's descendants into a bounded tree."""

from dataclasses import dataclass, field


@dataclass
class DescendantFamily:
    handle: str
    partner_handle: str | None
    children: list["DescendantNode"] = field(default_factory=list)


@dataclass
class DescendantNode:
    handle: str | tuple[str, str]
    families: list[DescendantFamily] = field(default_factory=list)
    collapse_marker_for: str | None = None
    collapsed_count: int = 0

    @property
    def children(self) -> list["DescendantNode"]:
        """Return the descendants in family order."""
        return [child for family in self.families for child in family.children]


def collapse_descendants(
    tree: DescendantNode | None, handles: set[str]
) -> DescendantNode | None:
    """Return a display copy with selected descendant branches collapsed."""
    if tree is None:
        return None

    def copy_node(node: DescendantNode) -> DescendantNode:
        copied = DescendantNode(handle=node.handle)
        if node.handle in handles and node.children:
            descendants = list(node.children)
            count = 0
            while descendants:
                descendant = descendants.pop()
                count += 1
                descendants.extend(descendant.children)
            marker = DescendantNode(
                handle=("collapsed", node.handle),
                collapse_marker_for=node.handle,
                collapsed_count=count,
            )
            marker_family = next(
                family for family in node.families if family.children
            )
            for family in node.families:
                children = [marker] if family is marker_family else []
                copied.families.append(
                    DescendantFamily(
                        family.handle,
                        family.partner_handle,
                        children,
                    )
                )
            return copied

        copied.families = [
            DescendantFamily(
                family.handle,
                family.partner_handle,
                [copy_node(child) for child in family.children],
            )
            for family in node.families
        ]
        return copied

    return copy_node(tree)


def build_descendant_tree(
    db,
    root_handle: str,
    max_depth: int,
    sort_children_partner: bool = False,
    show_only_male_descendants: bool = False,
) -> DescendantNode | None:
    """Build a cycle-safe descendant tree rooted at a person handle."""
    if not root_handle:
        return None

    root = db.get_person_from_handle(root_handle)
    if root is None:
        return None

    seen = set()

    def visit(person, depth: int) -> DescendantNode | None:
        handle = person.get_handle()
        if handle in seen:
            return None

        seen.add(handle)
        node = DescendantNode(handle=handle)
        at_depth_limit = depth >= max_depth

        family_handles = person.get_family_handle_list()
        if sort_children_partner:
            family_handles = _sort_by_dated_slots(
                family_handles,
                lambda handle_to_sort: _marriage_sort_value(
                    db, db.get_family_from_handle(handle_to_sort)
                ),
            )

        for family_handle in family_handles:
            family = db.get_family_from_handle(family_handle)
            if family is None:
                continue

            father_handle = family.get_father_handle()
            mother_handle = family.get_mother_handle()
            if father_handle == handle:
                partner_handle = mother_handle
            elif mother_handle == handle:
                partner_handle = father_handle
            else:
                partner_handle = None
            if (
                partner_handle
                and db.get_person_from_handle(partner_handle) is None
            ):
                partner_handle = None

            family_node = DescendantFamily(
                handle=family_handle,
                partner_handle=partner_handle,
            )
            child_refs = family.get_child_ref_list()
            if sort_children_partner:
                child_refs = _sort_by_dated_slots(
                    child_refs,
                    lambda ref_to_sort: _birth_sort_value(db, ref_to_sort),
                )
            for child_ref in child_refs:
                child_handle = child_ref.ref
                if at_depth_limit:
                    continue
                child = db.get_person_from_handle(child_handle)
                if child is None:
                    continue
                if (
                    show_only_male_descendants
                    and child.get_gender() == child.FEMALE
                ):
                    continue
                child_node = visit(child, depth + 1)
                if child_node is not None:
                    family_node.children.append(child_node)

            if child_refs or partner_handle is not None:
                node.families.append(family_node)

        return node

    return visit(root, 1)


def _sort_by_dated_slots(items, date_value):
    """Sort dated items while leaving undated items in their original slots."""
    dated_slots = []
    dated_items = []
    for index, item in enumerate(items):
        value = date_value(item)
        if value is not None:
            dated_slots.append(index)
            dated_items.append((value, item))

    if len(dated_items) < 2:
        return items

    result = list(items)
    for index, (_value, item) in zip(
        dated_slots,
        sorted(dated_items, key=lambda entry: entry[0]),
        strict=False,
    ):
        result[index] = item
    return result


def _birth_sort_value(db, child_ref):
    person = db.get_person_from_handle(child_ref.ref)
    if person is None:
        return None
    return _event_sort_value(db, person.get_birth_ref())


def _marriage_sort_value(db, family):
    if family is None:
        return None
    for event_ref in family.get_event_ref_list():
        event = db.get_event_from_handle(event_ref.ref)
        if (
            event is None
            or not event.get_type().is_marriage()
            or not (
                event_ref.get_role().is_primary()
                or event_ref.get_role().is_family()
            )
        ):
            continue
        return _event_sort_value(db, event_ref)
    return None


def _event_sort_value(db, event_ref):
    if event_ref is None:
        return None
    event = db.get_event_from_handle(event_ref.ref)
    if event is None:
        return None
    date = event.get_date_object()
    value = date.get_sort_value()
    if date.is_empty() or not value:
        return None
    return value


@dataclass
class ParentFamily:
    """Main parent family of displayed generation-0 people."""

    handle: str
    parent_handles: list[str]
    child_handles: list[str]


def build_parent_families(
    db, tree: DescendantNode | None, show_spouses: bool
) -> list[ParentFamily]:
    """
    Return the main parent families of the root and its displayed partners.

    Parents already displayed elsewhere are omitted; a family shared by the
    root and a partner is returned once.
    """
    if tree is None:
        return []

    displayed = set()
    for node in _walk_nodes(tree):
        displayed.add(node.handle)
        if show_spouses:
            displayed.update(
                family.partner_handle
                for family in node.families
                if family.partner_handle is not None
            )

    children = [tree.handle]
    if show_spouses:
        for family in tree.families:
            if (
                family.partner_handle is not None
                and family.partner_handle not in children
            ):
                children.append(family.partner_handle)

    families: dict[str, ParentFamily] = {}
    for child_handle in children:
        person = db.get_person_from_handle(child_handle)
        if person is None:
            continue
        family_handle = person.get_main_parents_family_handle()
        if not family_handle:
            continue
        if family_handle in families:
            families[family_handle].child_handles.append(child_handle)
            continue
        family = db.get_family_from_handle(family_handle)
        if family is None:
            continue
        parents = []
        for parent_handle in (
            family.get_father_handle(),
            family.get_mother_handle(),
        ):
            if (
                parent_handle
                and parent_handle not in displayed
                and db.get_person_from_handle(parent_handle) is not None
            ):
                displayed.add(parent_handle)
                parents.append(parent_handle)
        if parents:
            families[family_handle] = ParentFamily(
                handle=family_handle,
                parent_handles=parents,
                child_handles=[child_handle],
            )
    return list(families.values())


def _walk_nodes(tree: DescendantNode):
    stack = [tree]
    while stack:
        node = stack.pop()
        yield node
        stack.extend(node.children)
