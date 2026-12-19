# Copyright (c) 2026, KTA Endustri Sistemleri San. ve Tic. Ltd. Sti. and Contributors
# See license.txt

import io
import unittest

from PIL import Image

from kta_system_utils.kta_zebra_utils.zpl_compiler import (
    compile_layout_to_zpl,
    convert_image_bytes_to_gfa,
    encode_gfa_rle,
    escape_zpl_text_value,
    mm_to_dots,
    sanitize_barcode_value,
)


class TestZplCompiler(unittest.TestCase):
    def test_mm_to_dots_203_and_300_dpi(self):
        self.assertEqual(mm_to_dots(100, 203), 799)
        self.assertEqual(mm_to_dots(50, 203), 400)
        self.assertEqual(mm_to_dots(100, 300), 1181)

    def test_compile_header_and_all_element_types(self):
        layout = {
            "elements": [
                {
                    "id": "t1",
                    "type": "text",
                    "x": 10,
                    "y": 5,
                    "w": 60,
                    "h": 8,
                    "content": "LOT {kod}: {data.doc.batch_no}",
                    "font": "0",
                    "font_height_mm": 4,
                    "align": "C",
                    "max_lines": 2,
                    "rotation": "N",
                    "reverse": True,
                },
                {
                    "id": "b1",
                    "type": "barcode_1d",
                    "x": 10,
                    "y": 15,
                    "w": 50,
                    "h": 12,
                    "symbology": "code128",
                    "content": "{data.doc.sut_barcode}",
                    "module_width": 2,
                    "show_text": True,
                    "rotation": "N",
                },
                {
                    "id": "q1",
                    "type": "barcode_2d",
                    "x": 70,
                    "y": 10,
                    "w": 20,
                    "h": 20,
                    "symbology": "qr",
                    "content": "{data.doc.name}",
                    "magnification": 5,
                    "error_correction": "Q",
                },
                {
                    "id": "d1",
                    "type": "barcode_2d",
                    "x": 70,
                    "y": 32,
                    "w": 15,
                    "h": 15,
                    "symbology": "datamatrix",
                    "content": "{data.item.item_code}",
                    "magnification": 4,
                },
                {
                    "id": "x1",
                    "type": "box",
                    "x": 2,
                    "y": 2,
                    "w": 96,
                    "h": 46,
                    "thickness_mm": 0.5,
                    "color": "B",
                    "filled": False,
                    "rounding": 2,
                },
                {
                    "id": "i1",
                    "type": "image",
                    "x": 5,
                    "y": 35,
                    "w": 10,
                    "h": 10,
                    "gfa_data": "FF00",
                    "total_bytes": 2,
                    "bytes_per_row": 1,
                },
            ]
        }
        zpl = compile_layout_to_zpl(layout, width_mm=100, height_mm=50, dpi=203, darkness=15, speed=4)
        self.assertTrue(zpl.startswith("^XA\n^CI28\n^PW799\n^LL400\n^MD15\n^PR4\n"))
        self.assertTrue(zpl.endswith("^XZ"))
        # Literal {kod} escaped to {{kod}}, binding {data.doc.batch_no} preserved
        self.assertIn("^FR", zpl)
        self.assertIn("^FH\\^FDLOT {{kod}}: {data.doc.batch_no}^FS", zpl)
        self.assertIn("^BY2^BCN,", zpl)
        self.assertIn("^BQN,2,5^FDQA,{data.doc.name}^FS", zpl)
        self.assertIn("^BXN,4,200^FD{data.item.item_code}^FS", zpl)
        self.assertIn("^GB", zpl)
        self.assertIn("^GFA,2,2,1,FF00^FS", zpl)

    def test_static_and_dynamic_zpl_escaping(self):
        self.assertEqual(escape_zpl_text_value("A^B~C\\D\nE"), "A\\5EB\\7EC\\5CD\\&E")
        self.assertEqual(sanitize_barcode_value("AB^CD~12\r\n34"), "ABCD1234")
        zpl = compile_layout_to_zpl(
            {"elements": [{"id": "t", "type": "text", "x": 0, "y": 0, "w": 40, "h": 5, "content": "5^2~{bad}"}]},
            50,
            25,
            203,
        )
        self.assertIn("^FH\\^FD5\\5E2\\7E{{bad}}^FS", zpl)

    def test_encode_gfa_rle_and_convert_large_logo_and_oversized_rejection(self):
        self.assertEqual(encode_gfa_rle(["00000000", "00000000", "FFFFFFFF"]), ",\n:\n!")
        buf = io.BytesIO()
        Image.new("RGB", (200, 200), "white").save(buf, format="PNG")
        res = convert_image_bytes_to_gfa(buf.getvalue(), width_mm=50, height_mm=50, dpi=300)
        self.assertGreater(res["total_bytes"], 0)
        self.assertLess(len(res["gfa_data"]), res["total_bytes"])  # RLE shrinks blank image dramatically
        self.assertTrue(res["preview_png_base64"].startswith("data:image/png;base64,"))
        with self.assertRaises(ValueError):
            convert_image_bytes_to_gfa(b"x" * (2 * 1024 * 1024 + 1), 20, 20, 203)
        with self.assertRaises(ValueError):
            convert_image_bytes_to_gfa(b"not-an-image", 20, 20, 203)
        for bad_w, bad_h, bad_dpi in (
            (10000, 20, 203),
            (20, 10000, 203),
            (0, 20, 203),
            (20, -5, 203),
            (20, 20, 1200),
            (20, 20, 0),
        ):
            with self.assertRaises(ValueError):
                convert_image_bytes_to_gfa(buf.getvalue(), width_mm=bad_w, height_mm=bad_h, dpi=bad_dpi)

    def test_barcode_variants_line_filled_box_and_font_width(self):
        layout = {
            "elements": [
                {"id": "t_fw", "type": "text", "x": 1, "y": 1, "w": 20, "h": 5, "content": "X", "font": "D", "font_height_mm": 3, "font_width_mm": 2},
                {"id": "b_ean", "type": "barcode_1d", "x": 1, "y": 8, "w": 30, "h": 10, "symbology": "ean13", "content": "123^456~{data.doc.ean}", "show_text": False, "rotation": "R"},
                {"id": "b_c39", "type": "barcode_1d", "x": 1, "y": 20, "w": 30, "h": 8, "symbology": "code39", "content": "{data.doc.code}\n", "module_width": 3, "show_text": True},
                {"id": "l1", "type": "line", "x": 0, "y": 18, "w": 50, "h": 0.5, "thickness_mm": 0.5, "color": "B"},
                {"id": "box_fill", "type": "box", "x": 40, "y": 1, "w": 10, "h": 6, "filled": True, "color": "W", "reverse": True},
            ]
        }
        zpl = compile_layout_to_zpl(layout, width_mm=60, height_mm=40, dpi=203)
        self.assertNotIn("^MD", zpl)
        self.assertNotIn("^PR", zpl)
        self.assertIn("^ADN,24,16^FB", zpl)
        self.assertIn("^BY2^BER,80,N,N^FD123456{data.doc.ean}^FS", zpl)
        self.assertIn("^BY3^B3N,N,64,Y,N^FD{data.doc.code}^FS", zpl)
        self.assertIn(f"^GB{mm_to_dots(50, 203)},{mm_to_dots(0.5, 203)},{mm_to_dots(0.5, 203)},B,0^FS", zpl)
        self.assertIn(f"^FR^GB{mm_to_dots(10, 203)},{mm_to_dots(6, 203)},{mm_to_dots(6, 203)},W,0^FS", zpl)

    def test_gfa_rle_runs_and_alpha_padding_and_dither(self):
        # 25 'A's -> gKA; 405 'B's -> zB (400) + KB (5)
        self.assertEqual(encode_gfa_rle(["A" * 25 + "B" * 405]), "gKAzBKB")
        self.assertEqual(encode_gfa_rle([]), "")

        # Transparent RGBA image must composite onto white (all zero bits, even with non-byte-aligned width)
        rgba = Image.new("RGBA", (10, 2), (0, 0, 0, 0))
        buf = io.BytesIO()
        rgba.save(buf, format="PNG")
        res = convert_image_bytes_to_gfa(buf.getvalue(), width_mm=1.25, height_mm=0.25, dpi=203)
        self.assertEqual(res["width_dots"], 10)
        self.assertEqual(res["height_dots"], 2)
        self.assertEqual(res["bytes_per_row"], 2)
        self.assertEqual(res["gfa_data"], ",\n:")

        # Solid black non-byte-aligned (10 dots -> 0xFFC0 per row, not 0xFFFF)
        black = Image.new("RGB", (10, 2), (0, 0, 0))
        buf2 = io.BytesIO()
        black.save(buf2, format="PNG")
        res_black = convert_image_bytes_to_gfa(buf2.getvalue(), width_mm=1.25, height_mm=0.25, dpi=203)
        # Row 0: FFC0 -> HFC,; Row 1: identical -> :
        self.assertEqual(res_black["gfa_data"], "HFC,\n:")

        # Dither mode succeeds
        gray = Image.new("L", (16, 16), 128)
        buf3 = io.BytesIO()
        gray.save(buf3, format="PNG")
        res_dither = convert_image_bytes_to_gfa(buf3.getvalue(), width_mm=2, height_mm=2, dpi=203, dither=True)
        self.assertGreater(len(res_dither["gfa_data"]), 0)

