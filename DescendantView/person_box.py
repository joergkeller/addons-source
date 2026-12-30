# Copyright (C) 2026 Jörg Keller
#
# This program is free software; you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation; either version 2 of the License, or
# (at your option) any later version.
#

"""Pedigree-style person boxes: styling, measuring and drawing."""

import os
from html import escape

from gi.repository import Gdk
from gi.repository import GdkPixbuf
from gi.repository import GLib
from gi.repository import PangoCairo

from gramps.gen.const import GRAMPS_LOCALE
from gramps.gen.utils.alive import probably_alive
from gramps.gen.datehandler import get_date
from gramps.gen.errors import DatabaseError
from gramps.gen.lib import EventType
from gramps.gen.utils.db import (
    get_birth_or_fallback,
    get_death_or_fallback,
    get_event_ref,
)
from gramps.gen.utils.file import media_path_full
from gramps.gen.utils.thumbnails import get_thumbnail_path
from gramps.gui.utils import (
    color_graph_box,
    get_contrast_color,
    hex_to_rgb_float,
)

from descendant_layout import pedigree_person_box_size

try:
    _trans = GRAMPS_LOCALE.get_addon_translator(__file__)
except ValueError:
    _trans = GRAMPS_LOCALE.translation
_ = _trans.gettext

# Lines of person text, as used by the Pedigree view for full-size boxes.
PERSON_LINES = 3


class PersonBox:
    """A measured person box, drawn like a PedigreeView person widget."""

    def __init__(self, textlayout, image, alive, bgcolor, bordercolor):
        self.textlayout = textlayout
        self.image = image
        self.alive = alive
        self.bgcolor = bgcolor
        self.bordercolor = bordercolor

    @property
    def size(self):
        """Return the minimum ``(width, height)`` of the box."""
        text_width, text_height = self.textlayout.get_pixel_size()
        return pedigree_person_box_size(
            text_width,
            text_height,
            self.image.get_width() if self.image else 0,
            self.image.get_height() if self.image else 0,
        )

    @staticmethod
    def _path(context, width, height):
        context.move_to(0, 5)
        context.curve_to(0, 2, 2, 0, 5, 0)
        context.line_to(width - 8, 0)
        context.curve_to(width - 5, 0, width - 3, 2, width - 3, 5)
        context.line_to(width - 3, height - 8)
        context.curve_to(
            width - 3, height - 5, width - 5, height - 3, width - 8, height - 3
        )
        context.line_to(5, height - 3)
        context.curve_to(2, height - 3, 0, height - 5, 0, height - 8)
        context.close_path()

    def draw(self, context, x, y, width, height):
        """Draw the box into the rectangle ``(x, y, width, height)``."""
        context.save()
        context.translate(x, y)

        # shadow
        context.save()
        context.translate(3, 3)
        self._path(context, width, height)
        context.set_source_rgba(*(self.bordercolor[:3] + (0.4,)))
        context.fill()
        context.restore()

        # background, image and deceased mark, clipped to the box
        context.save()
        self._path(context, width, height)
        context.clip()
        self._path(context, width, height)
        context.set_source_rgb(*self.bgcolor[:3])
        context.fill()
        if self.image:
            Gdk.cairo_set_source_pixbuf(
                context, self.image, width - 4 - self.image.get_width(), 1
            )
            context.paint()
        if self.alive is False:
            context.set_source_rgb(0, 0, 0)
            context.set_line_width(2)
            context.move_to(0, 10)
            context.line_to(10, 0)
            context.stroke()
        context.restore()

        # border
        self._path(context, width, height)
        context.set_line_width(2)
        context.set_source_rgb(*self.bordercolor[:3])
        context.stroke()

        # text
        context.move_to(5, 4)
        context.set_source_rgb(*get_contrast_color(self.bgcolor)[:3])
        PangoCairo.show_layout(context, self.textlayout)
        context.restore()


class PersonBoxFactory:
    """Create person boxes from database persons and display options."""

    def __init__(
        self, dbstate, format_helper, show_images=True, show_tags=False
    ):
        self.dbstate = dbstate
        self.format_helper = format_helper
        self.show_images = show_images
        self.show_tags = show_tags

    def create_marriage_date(self, context, font_desc, family_handle):
        """Measure the family's marriage date using Gramps date formatting."""
        db = self.dbstate.db
        family = db.get_family_from_handle(family_handle)
        marriage_ref = get_event_ref(db, family, EventType.MARRIAGE)
        if marriage_ref is None:
            return None
        marriage = db.get_event_from_handle(marriage_ref.ref)
        if marriage is None or marriage.get_date_object().is_empty():
            return None
        textlayout = PangoCairo.create_layout(context)
        textlayout.set_font_description(font_desc)
        textlayout.set_markup(
            "<small>%s %s</small>"
            % (escape(self.format_helper.marr), escape(get_date(marriage))),
            -1,
        )
        return textlayout

    def create(
        self,
        context,
        font_desc,
        handle,
        simplified=False,
        maxlines=PERSON_LINES,
        allow_images=True,
    ):
        """
        Return a PersonBox for the person handle, or None if missing.

        A simplified box shows only the name and life years, without image.
        Otherwise maxlines selects name, life years, dates, or dates and places.
        """
        db = self.dbstate.db
        person = db.get_person_from_handle(handle)
        if person is None:
            return None
        status_error = None
        try:
            alive = probably_alive(person, db)
        except DatabaseError as error:
            # Gramps wraps recursion errors in a translated DatabaseError.
            if not isinstance(error.__context__, RecursionError):
                raise
            alive = None
            status_error = str(error)
        if simplified or maxlines == 2:
            text = self.format_helper.format_person(person, 1, True)
            years = self.life_years(
                self._event_year(get_birth_or_fallback(db, person)),
                self._event_year(get_death_or_fallback(db, person)),
            )
            if years:
                text += "\n" + escape(years)
        else:
            text = self.format_helper.format_person(person, maxlines, True)
            if maxlines >= 3 and alive is not False:
                death = get_death_or_fallback(db, person)
                if death is None or death.get_date_object().is_empty():
                    # Five-line formatting also has a death-place line.
                    if maxlines >= 5:
                        text = text.rsplit("\n", 2)[0]
                    else:
                        text = text.rsplit("\n", 1)[0]
        if status_error is not None and not simplified:
            text += "\n" + escape(_("Life status unknown"))
            text += "\n" + escape(status_error)
        textlayout = PangoCairo.create_layout(context)
        textlayout.set_font_description(font_desc)
        textlayout.set_markup(text, -1)
        image = (
            self._get_image(db, person)
            if self.show_images
            and allow_images
            and not simplified
            and maxlines != 2
            else None
        )
        bgcolor, bordercolor = color_graph_box(
            alive, person.get_gender() if alive is not None else None
        )
        if self.show_tags and alive is not None:
            bgcolor = self._tag_color(db, person, bgcolor)
        return PersonBox(
            textlayout,
            image,
            alive,
            hex_to_rgb_float(bgcolor),
            hex_to_rgb_float(bordercolor),
        )

    @staticmethod
    def _event_year(event):
        if event is None:
            return 0
        return event.get_date_object().get_year()

    @staticmethod
    def life_years(birth_year, death_year):
        """Return life years such as ``1941-2026``, ``1941-`` or ``-2026``."""
        if not birth_year and not death_year:
            return ""
        return "%s-%s" % (birth_year or "", death_year or "")

    @staticmethod
    def _tag_color(db, person, default):
        color = default
        for tag_handle in person.get_tag_list():
            tag = db.get_tag_from_handle(tag_handle)
            if tag.get_color() not in ("#000000", "#000000000000"):
                color = tag.get_color()
        return color

    @staticmethod
    def _get_image(db, person):
        """Return the person's thumbnail, like PedigreeView's get_image."""
        media_list = person.get_media_list()
        if not media_list:
            return None
        photo = media_list[0]
        media = db.get_media_from_handle(photo.get_reference_handle())
        if media is None:
            return None
        mime_type = media.get_mime_type()
        if not mime_type or mime_type[0:5] != "image":
            return None
        image_path = get_thumbnail_path(
            media_path_full(db, media.get_path()),
            rectangle=photo.get_rectangle(),
        )
        if not image_path or not os.path.exists(image_path):
            return None
        try:
            return GdkPixbuf.Pixbuf.new_from_file(image_path)
        except GLib.Error:
            return None
