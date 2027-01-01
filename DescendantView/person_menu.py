# Copyright (C) 2026 Jörg Keller
#
# This program is free software; you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation; either version 2 of the License, or
# (at your option) any later version.
#

"""Person box context menu, like the one of the Pedigree view."""

from html import escape
from collections.abc import Callable, Iterable
from contextlib import suppress

from gi.repository import Gdk
from gi.repository import Gtk

from gramps.gen.const import GRAMPS_LOCALE
from gramps.gen.display.name import displayer as name_displayer
from gramps.gen.errors import WindowActiveError
from gramps.gen.utils.db import (
    find_children,
    find_parents,
    find_witnessed_people,
)
from gramps.gui.editors import EditPerson

try:
    _trans = GRAMPS_LOCALE.get_addon_translator(__file__)
except ValueError:
    _trans = GRAMPS_LOCALE.translation
_ = _trans.gettext


class PersonMenu:
    """
    Build and show the right-click menu of a person box.

    ``view`` is the ``NavigationView`` providing database, UI state, history
    navigation and ``change_active``.
    """

    def __init__(self, view, format_helper):
        self.view = view
        self.format_helper = format_helper
        self.menu = None

    @property
    def db(self):
        return self.view.dbstate.db

    def popup(self, person_handle: str, event):
        person = self.db.get_person_from_handle(person_handle)
        if person is None:
            return False
        self.menu = Gtk.Menu()
        self.menu.set_reserve_toggle_size(False)

        self._append(
            self.menu,
            Gtk.MenuItem(label=name_displayer.display(person)),
            self._go,
            person_handle,
        )
        self._append(
            self.menu,
            Gtk.MenuItem.new_with_mnemonic(_("_Edit")),
            self._edit_person,
            person_handle,
        )
        self._append(
            self.menu,
            Gtk.MenuItem.new_with_mnemonic(_("_Copy")),
            self._copy_person,
            person_handle,
        )
        collapsed = self.view.is_descendants_collapsed(person_handle)
        descendants = Gtk.MenuItem(
            label=_("Expand descendants")
            if collapsed
            else _("Collapse descendants")
        )
        descendants.set_sensitive(
            self.view.has_displayed_descendants(person_handle)
        )
        descendants.connect(
            "activate", self._toggle_descendants, person_handle
        )
        self.menu.append(descendants)
        self._append_submenu(_("Spouses"), self._spouses(person), False)
        self._append_submenu(_("Siblings"), self._siblings(person), True)
        self._append_submenu(
            _("Children"), find_children(self.db, person), True
        )
        self._append_submenu(
            _("Parents"), find_parents(self.db, person), True, find_parents
        )
        self._append_submenu(
            _("Related"), find_witnessed_people(self.db, person), False
        )
        self.menu.append(Gtk.SeparatorMenuItem())
        self._append_navigation(person_handle)
        self.menu.show_all()
        self.menu.popup_at_pointer(event)
        return True

    def _spouses(self, person):
        handles = []
        for family_handle in person.get_family_handle_list():
            family = self.db.get_family_from_handle(family_handle)
            if family is None:
                continue
            if family.get_father_handle() == person.get_handle():
                handles.append(family.get_mother_handle())
            else:
                handles.append(family.get_father_handle())
        return handles

    def _siblings(self, person):
        handles = []
        for family_handle in person.get_parent_family_handle_list():
            family = self.db.get_family_from_handle(family_handle)
            if family is None:
                continue
            for child_ref in family.get_child_ref_list():
                if child_ref.ref != person.get_handle():
                    handles.append(child_ref.ref)
        return handles

    def _append_submenu(
        self,
        label: str,
        handles: Iterable[str | None],
        mark: bool,
        has_more=find_children,
    ) -> None:
        """
        Append a submenu with one entry per existing person.

        With ``mark``, persons for whom ``has_more`` finds relatives are shown
        in bold italics, as in the Pedigree view.
        """
        item = Gtk.MenuItem(label=label)
        self.menu.append(item)
        submenu: Gtk.Menu | None = None
        for handle in handles:
            if not handle:
                continue
            other = self.db.get_person_from_handle(handle)
            if other is None:
                continue
            if submenu is None:
                submenu = Gtk.Menu()
                submenu.set_reserve_toggle_size(False)
                item.set_submenu(submenu)
            name = escape(name_displayer.display(other))
            if mark and has_more(self.db, other):
                name = "<b><i>%s</i></b>" % name
            text = Gtk.Label(label=name)
            text.set_use_markup(True)
            text.set_halign(Gtk.Align.START)
            entry = Gtk.MenuItem()
            entry.add(text)
            self._append(submenu, entry, self._go, handle)
        item.set_sensitive(submenu is not None)

    def _append_navigation(self, person_handle: str):
        view = self.view
        history = view.uistate.get_history(
            view.navigation_type(), view.navigation_group()
        )
        entries = (
            (_("_Previous"), view.back_clicked, not history.at_front()),
            (_("_Next"), view.fwd_clicked, not history.at_end()),
            (
                _("_Home"),
                self._home,
                self.db.get_default_person() is not None,
            ),
        )
        for label, callback, sensitive in entries:
            item = Gtk.MenuItem.new_with_mnemonic(label)
            item.set_sensitive(sensitive)
            item.connect("activate", callback)
            self.menu.append(item)
        self._append(
            self.menu,
            Gtk.MenuItem.new_with_mnemonic(_("Set _Home Person")),
            self._set_home,
            person_handle,
        )

    @staticmethod
    def _append(
        menu: Gtk.Menu,
        item: Gtk.MenuItem,
        callback: Callable[[Gtk.MenuItem, str], None],
        handle: str,
    ) -> None:
        item.connect("activate", callback, handle)
        menu.append(item)

    def _go(self, _item: Gtk.MenuItem, person_handle: str) -> None:
        self.view.change_active(person_handle)

    def _home(self, _item=None):
        default_person = self.db.get_default_person()
        if default_person is not None:
            self.view.change_active(default_person.get_handle())

    def _set_home(self, _item: Gtk.MenuItem, person_handle: str) -> None:
        self.db.set_default_person_handle(person_handle)
        self._home()

    def _edit_person(self, _item: Gtk.MenuItem, person_handle: str) -> None:
        person = self.db.get_person_from_handle(person_handle)
        if person is None:
            return
        with suppress(WindowActiveError):
            EditPerson(self.view.dbstate, self.view.uistate, [], person)

    def _copy_person(self, _item: Gtk.MenuItem, person_handle: str) -> None:
        person = self.db.get_person_from_handle(person_handle)
        if person is None:
            return
        clipboard = Gtk.Clipboard.get_for_display(
            Gdk.Display.get_default(), Gdk.SELECTION_CLIPBOARD
        )
        clipboard.set_text(self.format_helper.format_person(person, 11), -1)

    def _toggle_descendants(
        self, _item: Gtk.MenuItem, person_handle: str
    ) -> None:
        self.view.toggle_descendants(person_handle)
