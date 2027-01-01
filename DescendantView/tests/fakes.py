# Copyright (C) 2026 Jörg Keller
#
# This program is free software; you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation; either version 2 of the License, or
# (at your option) any later version.
#

"""Minimal stand-ins for the Gramps database objects used in tests."""


class FakeDate:
    def __init__(self, sort_value):
        self.sort_value = sort_value

    def is_empty(self):
        return self.sort_value is None

    def get_sort_value(self):
        return self.sort_value or 0


class FakeEvent:
    def __init__(self, sort_value, is_marriage=False):
        self.date = FakeDate(sort_value)
        self.marriage = is_marriage

    def get_date_object(self):
        return self.date

    def get_type(self):
        return self

    def is_marriage(self):
        return self.marriage


class FakeEventRef:
    def __init__(self, handle, primary=True, family=False):
        self.ref = handle
        self.primary = primary
        self.family = family

    def get_role(self):
        return self

    def is_primary(self):
        return self.primary

    def is_family(self):
        return self.family


class FakePerson:
    FEMALE = 0
    MALE = 1
    UNKNOWN = 2
    OTHER = 3

    def __init__(
        self,
        handle,
        family_handles=None,
        parent_handles=None,
        birth_ref=None,
        gender=UNKNOWN,
    ):
        self.handle = handle
        self._family_handles = family_handles or []
        self._parent_handles = parent_handles or []
        self._birth_ref = birth_ref
        self._gender = gender

    def get_handle(self):
        return self.handle

    def get_gender(self):
        return self._gender

    def get_family_handle_list(self):
        return self._family_handles

    def get_parent_family_handle_list(self):
        return self._parent_handles

    def get_main_parents_family_handle(self):
        return self._parent_handles[0] if self._parent_handles else None

    def get_birth_ref(self):
        return self._birth_ref


class FakeFamily:
    def __init__(
        self, handle, children, father=None, mother=None, event_refs=None
    ):
        self.handle = handle
        self._children = children
        self._father = father
        self._mother = mother
        self._event_refs = event_refs or []

    def get_handle(self):
        return self.handle

    def get_father_handle(self):
        return self._father

    def get_mother_handle(self):
        return self._mother

    def get_child_ref_list(self):
        return [
            type("ChildRef", (), {"ref": handle})()
            for handle in self._children
        ]

    def get_event_ref_list(self):
        return self._event_refs


class FakeDb:
    def __init__(self, people, families, events=None):
        self.people = people
        self.families = families
        self.events = events or {}

    def get_person_from_handle(self, handle):
        return self.people.get(handle)

    def get_family_from_handle(self, handle):
        return self.families.get(handle)

    def get_event_from_handle(self, handle):
        return self.events.get(handle)
