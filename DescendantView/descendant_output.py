# Copyright (C) 2026 Jörg Keller
#
# This program is free software; you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation; either version 2 of the License, or
# (at your option) any later version.
#

"""Full-tree Cairo output, independent of GTK and the visible viewport."""

# ------------------------------------------------------------------------
# Standard Python modules
# ------------------------------------------------------------------------
import math
import os
import tempfile
from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import cairo


MAX_PNG_DIMENSION = 32767
MAX_PNG_BYTES = 256 * 1024 * 1024


def output_filename(filename: str, file_format: str) -> str:
    """Use the selected format's extension before checking for overwrites."""
    return os.path.splitext(filename)[0] + "." + file_format


@dataclass(frozen=True)
class SceneSnapshot:
    """A recorded tree in screen pixels, with its font-map resolution."""

    surface: "cairo.RecordingSurface"
    width: int
    height: int
    pixels_per_inch: float


def fit_to_page(
    width: float, height: float, page_width: float, page_height: float
) -> tuple[float, float, float]:
    """Return scale and centered offsets within the printable page."""
    dimensions = (width, height, page_width, page_height)
    if any(not math.isfinite(value) or value <= 0 for value in dimensions):
        raise ValueError("Scene and page dimensions must be positive")
    scale = min(page_width / width, page_height / height)
    return (
        scale,
        (page_width - width * scale) / 2,
        (page_height - height * scale) / 2,
    )


def draw_print_page(
    snapshot: SceneSnapshot,
    context: "cairo.Context",
    page_width: float,
    page_height: float,
) -> None:
    """Fit the recorded tree onto one page without changing its aspect."""
    scale, x, y = fit_to_page(
        snapshot.width, snapshot.height, page_width, page_height
    )
    context.save()
    try:
        context.rectangle(0, 0, page_width, page_height)
        context.clip()
        context.set_source_rgb(1, 1, 1)
        context.paint()
        context.translate(x, y)
        context.scale(scale, scale)
        context.set_source_surface(snapshot.surface, 0, 0)
        context.paint()
    finally:
        context.restore()


def export_scene(
    snapshot: SceneSnapshot,
    filename: str | os.PathLike[str],
    file_format: str,
) -> None:
    """Finalize full-tree output before replacing the selected destination."""
    # Cairo is already supplied by Gramps; pure geometry tests do not need it.
    import cairo

    if file_format not in ("pdf", "png", "svg"):
        raise ValueError("Unsupported descendant output format")
    if (
        snapshot.width <= 0
        or snapshot.height <= 0
        or not math.isfinite(snapshot.pixels_per_inch)
        or snapshot.pixels_per_inch <= 0
    ):
        raise ValueError("Invalid scene dimensions or resolution")
    if file_format == "png" and (
        snapshot.width > MAX_PNG_DIMENSION
        or snapshot.height > MAX_PNG_DIMENSION
        or snapshot.width * snapshot.height * 4 > MAX_PNG_BYTES
    ):
        raise OverflowError("PNG surface exceeds the raster size limit")

    filename = os.path.abspath(filename)
    descriptor, temporary = tempfile.mkstemp(
        prefix=".descendant-",
        suffix="." + file_format,
        dir=os.path.dirname(filename),
    )
    os.close(descriptor)
    try:
        if file_format == "png":
            scale = 1
            surface = cairo.ImageSurface(
                cairo.FORMAT_ARGB32, snapshot.width, snapshot.height
            )
        else:
            scale = 72 / snapshot.pixels_per_inch
            surface_type = (
                cairo.PDFSurface if file_format == "pdf" else cairo.SVGSurface
            )
            surface = surface_type(
                temporary, snapshot.width * scale, snapshot.height * scale
            )
            if file_format == "svg" and hasattr(surface, "set_document_unit"):
                surface.set_document_unit(cairo.SVG_UNIT_PT)
        try:
            context = cairo.Context(surface)
            context.set_source_rgb(1, 1, 1)
            context.paint()
            context.scale(scale, scale)
            context.set_source_surface(snapshot.surface, 0, 0)
            context.paint()
            if file_format == "png":
                surface.write_to_png(temporary)
            elif file_format == "pdf":
                context.show_page()
        finally:
            surface.finish()
        os.replace(temporary, filename)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)
