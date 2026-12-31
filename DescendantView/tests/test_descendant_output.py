# Copyright (C) 2026 Jörg Keller
#
# This program is free software; you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation; either version 2 of the License, or
# (at your option) any later version.
#

"""Full-tree output geometry and real Cairo export regressions."""

import re
import sys
import tempfile
import unittest
from xml.etree import ElementTree
import zlib
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch

ADDON_DIR = str(Path(__file__).resolve().parent.parent)
if ADDON_DIR not in sys.path:
    sys.path.insert(0, ADDON_DIR)

from descendant_output import (
    SceneSnapshot,
    draw_print_page,
    export_scene,
    fit_to_page,
    output_filename,
)

try:
    import cairo
except ImportError:
    cairo = None


class TestOutputGeometry(unittest.TestCase):
    def test_wide_and_tall_trees_fit_portrait_and_landscape_pages(self):
        for width, height in ((1200, 300), (300, 1200)):
            for page_width, page_height in ((540, 720), (720, 540)):
                with self.subTest(
                    tree=(width, height), page=(page_width, page_height)
                ):
                    scale, x, y = fit_to_page(
                        width, height, page_width, page_height
                    )
                    self.assertGreater(scale, 0)
                    self.assertGreaterEqual(x, 0)
                    self.assertGreaterEqual(y, 0)
                    self.assertAlmostEqual(x * 2 + width * scale, page_width)
                    self.assertAlmostEqual(y * 2 + height * scale, page_height)
                    self.assertTrue(
                        x == 0 or y == 0, "One dimension must fit exactly"
                    )

    def test_empty_and_nonfinite_page_dimensions_are_rejected(self):
        for value in (0, -1, float("inf"), float("nan")):
            with self.subTest(value=value), self.assertRaises(ValueError):
                fit_to_page(200, 100, value, 500)

    def test_selected_format_normalizes_destination_before_overwriting(self):
        self.assertEqual(
            output_filename("/tmp/tree.PDF", "png"), "/tmp/tree.png"
        )
        self.assertEqual(output_filename("/tmp/tree", "svg"), "/tmp/tree.svg")
        self.assertEqual(
            output_filename("/tmp/tree.family.PNG", "png"),
            "/tmp/tree.family.png",
        )


@unittest.skipUnless(cairo is not None, "Cairo is not available")
class TestCairoExport(unittest.TestCase):
    def setUp(self):
        resources = ExitStack()
        self.addCleanup(resources.close)
        self.path = Path(
            resources.enter_context(tempfile.TemporaryDirectory())
        )
        surface = cairo.RecordingSurface(cairo.CONTENT_COLOR_ALPHA, None)
        context = cairo.Context(surface)
        context.set_source_rgb(0, 0, 1)
        context.rectangle(10, 10, 40, 30)
        context.fill()
        context.set_source_rgb(1, 0, 0)
        context.rectangle(280, 200, 30, 30)
        context.fill()
        self.snapshot = SceneSnapshot(surface, 320, 240, 96)

    @staticmethod
    def pixel(surface, x, y):
        surface.flush()
        offset = y * surface.get_stride() + x * 4
        return int.from_bytes(
            surface.get_data()[offset : offset + 4], sys.byteorder
        )

    def test_png_preserves_native_dimensions_and_offscreen_content(self):
        filename = self.path / "tree.png"
        export_scene(self.snapshot, filename, "png")
        surface = cairo.ImageSurface.create_from_png(str(filename))
        self.assertEqual(
            (surface.get_width(), surface.get_height()), (320, 240)
        )
        self.assertEqual(self.pixel(surface, 0, 0), 0xFFFFFFFF)
        self.assertEqual(self.pixel(surface, 290, 210), 0xFFFF0000)

    def test_pdf_has_one_full_tree_custom_page_in_points(self):
        filename = self.path / "tree.pdf"
        export_scene(self.snapshot, filename, "pdf")
        data = filename.read_bytes()
        self.assertTrue(data.startswith(b"%PDF-"))
        objects = data + b"".join(
            zlib.decompress(stream)
            for stream in re.findall(
                rb"\bstream\r?\n(.*?)\r?\nendstream", data, re.DOTALL
            )
        )
        self.assertRegex(objects, rb"/Count 1\b")
        media_box = re.search(
            rb"/MediaBox\s*\[\s*0\s+0\s+([\d.]+)\s+([\d.]+)\s*\]", objects
        )
        self.assertIsNotNone(media_box)
        self.assertEqual(
            tuple(float(value) for value in media_box.groups()), (240, 180)
        )
        self.assertTrue(data.rstrip().endswith(b"%%EOF"))

    def test_svg_preserves_full_tree_vector_dimensions_and_content(self):
        filename = self.path / "tree.svg"
        export_scene(self.snapshot, filename, "svg")
        root = ElementTree.parse(filename).getroot()
        self.assertEqual(root.attrib["viewBox"], "0 0 240 180")
        self.assertTrue(root.findall(".//{http://www.w3.org/2000/svg}path"))
        self.assertIn(
            "rgb(100%,0%,0%)",
            re.sub(r"\s+", "", filename.read_text()),
        )

    def test_single_print_page_contains_both_ends_of_tree(self):
        surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, 160, 160)
        context = cairo.Context(surface)
        draw_print_page(self.snapshot, context, 160, 160)
        self.assertEqual(self.pixel(surface, 0, 0), 0xFFFFFFFF)
        self.assertEqual(self.pixel(surface, 145, 125), 0xFFFF0000)
        self.assertEqual(self.pixel(surface, 15, 30), 0xFF0000FF)

    def test_failed_export_preserves_destination_and_cleans_temporary_file(
        self,
    ):
        filename = self.path / "tree.pdf"
        filename.write_bytes(b"existing document")
        with patch(
            "descendant_output.os.replace",
            side_effect=OSError("Cannot replace destination"),
        ), self.assertRaises(OSError):
            export_scene(self.snapshot, filename, "pdf")
        self.assertEqual(filename.read_bytes(), b"existing document")
        self.assertEqual(list(self.path.iterdir()), [filename])

    def test_failed_surface_creation_cleans_temporary_file(self):
        with patch.object(
            cairo, "PDFSurface", side_effect=cairo.Error("Surface failed")
        ), self.assertRaises(cairo.Error):
            export_scene(self.snapshot, self.path / "tree.pdf", "pdf")
        self.assertEqual(list(self.path.iterdir()), [])

    def test_oversized_png_is_rejected_without_creating_or_replacing_output(
        self,
    ):
        filename = self.path / "tree.png"
        filename.write_bytes(b"existing image")
        for width, height in ((40000, 10), (10000, 10000)):
            with self.subTest(size=(width, height)):
                snapshot = SceneSnapshot(
                    self.snapshot.surface, width, height, 96
                )
                with self.assertRaises(OverflowError):
                    export_scene(snapshot, filename, "png")
                self.assertEqual(filename.read_bytes(), b"existing image")
                self.assertEqual(list(self.path.iterdir()), [filename])


if __name__ == "__main__":
    unittest.main()
