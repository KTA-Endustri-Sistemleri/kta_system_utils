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

    def test_reverse_text_emits_black_background_box(self):
        layout = {
            "elements": [
                {
                    "id": "rev_n",
                    "type": "text",
                    "x": 2,
                    "y": 1,
                    "w": 10.01,
                    "h": 5,
                    "content": "KTA",
                    "font": "0",
                    "font_height_mm": 4.88,
                    "font_width_mm": 5.76,
                    "align": "L",
                    "max_lines": 1,
                    "rotation": "N",
                    "reverse": True,
                },
                {
                    "id": "rev_r",
                    "type": "text",
                    "x": 10,
                    "y": 10,
                    "w": 20,
                    "h": 6,
                    "content": "SIDE",
                    "font": "0",
                    "font_height_mm": 4,
                    "align": "L",
                    "max_lines": 1,
                    "rotation": "R",
                    "reverse": True,
                },
                {
                    "id": "rev_zero_h",
                    "type": "text",
                    "x": 5,
                    "y": 20,
                    "w": 15,
                    "h": 0,
                    "content": "AUTO",
                    "font": "0",
                    "font_height_mm": 4,
                    "align": "L",
                    "max_lines": 1,
                    "rotation": "N",
                    "reverse": True,
                },
                {
                    "id": "normal",
                    "type": "text",
                    "x": 5,
                    "y": 30,
                    "w": 15,
                    "h": 5,
                    "content": "PLAIN",
                    "font": "0",
                    "font_height_mm": 4,
                    "align": "L",
                    "max_lines": 1,
                    "rotation": "N",
                    "reverse": False,
                },
            ]
        }
        zpl = compile_layout_to_zpl(layout, width_mm=100, height_mm=60, dpi=203)
        self.assertIn(
            "^FO16,8^GB80,40,40,B,0^FS\n^FO16,8^FR^A0N,39,46^FB80,1,0,L,0^FH\\^FDKTA^FS",
            zpl,
        )
        # Rotated reverse text swaps background box (w, h) -> (h, w); valign="T" puts R text at x + (h - fh)
        w_r = mm_to_dots(20, 203)
        h_r = mm_to_dots(6, 203)
        fh_r = mm_to_dots(4, 203)
        tx_r = 80 + max(0, h_r - fh_r)
        self.assertIn(
            f"^FO80,80^GB{h_r},{w_r},{min(h_r, w_r)},B,0^FS\n^FO{tx_r},80^FR^A0R,",
            zpl,
        )
        # h == 0 falls back to positive height box based on fh * max_lines * 1.15
        fh_auto = mm_to_dots(4, 203)
        expected_h = max(1, round(fh_auto * 1 * 1.15))
        w_auto = mm_to_dots(15, 203)
        self.assertIn(
            f"^FO40,160^GB{w_auto},{expected_h},{min(w_auto, expected_h)},B,0^FS\n^FO40,160^FR^A0N,",
            zpl,
        )
        # Non-reverse text must NOT emit a ^GB box immediately before it
        self.assertNotIn("^GB120,40,40,B,0^FS\n^FO40,240^A0N", zpl)
        self.assertIn("\n^FO40,240^A0N,", zpl)

    def test_rotated_line_and_box_center_rotation(self):
        layout = {
            "elements": [
                {
                    "id": "line_r",
                    "type": "line",
                    "x": 58.06,
                    "y": 31.03,
                    "w": 11.01,
                    "h": 0.5,
                    "rotation": "R",
                    "thickness_mm": 0.5,
                    "color": "B",
                    "filled": False,
                    "rounding": 0,
                    "reverse": False,
                },
                {
                    "id": "line_b",
                    "type": "line",
                    "x": 58.06,
                    "y": 31.03,
                    "w": 11.01,
                    "h": 0.5,
                    "rotation": "B",
                    "thickness_mm": 0.5,
                    "color": "B",
                },
                {
                    "id": "line_i",
                    "type": "line",
                    "x": 58.06,
                    "y": 31.03,
                    "w": 11.01,
                    "h": 0.5,
                    "rotation": "I",
                    "thickness_mm": 0.5,
                    "color": "B",
                },
                {
                    "id": "box_r",
                    "type": "box",
                    "x": 10,
                    "y": 20,
                    "w": 20,
                    "h": 10,
                    "rotation": "R",
                    "thickness_mm": 0.5,
                    "color": "B",
                    "filled": False,
                    "rounding": 1,
                },
            ]
        }
        zpl = compile_layout_to_zpl(layout, width_mm=100, height_mm=60, dpi=203)
        lines = zpl.splitlines()
        self.assertEqual(lines[4], "^FO506,206^GB4,88,4,B,0^FS")
        self.assertEqual(lines[5], "^FO506,206^GB4,88,4,B,0^FS")
        self.assertEqual(lines[6], "^FO464,248^GB88,4,4,B,0^FS")
        # Box (10,20,20,10) rotated R around center -> x=15, y=15, w=10, h=20
        bx = mm_to_dots(15, 203)
        by = mm_to_dots(15, 203)
        bw = mm_to_dots(10, 203)
        bh = mm_to_dots(20, 203)
        bt = mm_to_dots(0.5, 203)
        self.assertEqual(lines[7], f"^FO{bx},{by}^GB{bw},{bh},{bt},B,1^FS")

    def test_text_vertical_alignment_top_middle_bottom_and_reverse(self):
        # Exact date badge math: 579/203*25.4=72.45mm, 8/203*25.4=1.00mm, 202->25.27mm, 40->5.00mm, 26->3.25mm
        base = {
            "type": "text",
            "x": 72.5,
            "y": 1,
            "w": 25.3,
            "h": 5,
            "content": "2026-12-18",
            "font": "0",
            "font_height_mm": 3.25,
            "font_width_mm": 2.75,
            "align": "C",
            "max_lines": 1,
            "rotation": "N",
            "reverse": True,
        }
        zpl_default = compile_layout_to_zpl({"elements": [{**base, "id": "d"}]}, 100, 60, 203)
        zpl_top = compile_layout_to_zpl({"elements": [{**base, "id": "t", "valign": "T"}]}, 100, 60, 203)
        zpl_mid = compile_layout_to_zpl({"elements": [{**base, "id": "m", "valign": "M"}]}, 100, 60, 203)
        zpl_bot = compile_layout_to_zpl({"elements": [{**base, "id": "b", "valign": "B"}]}, 100, 60, 203)

        self.assertIn("^FO579,8^GB202,40,40,B,0^FS\n^FO579,8^FR^A0N,26,22^FB202,1,0,C,0^FH\\^FD2026-12-18^FS", zpl_default)
        self.assertIn("^FO579,8^GB202,40,40,B,0^FS\n^FO579,8^FR^A0N,26,22^FB202,1,0,C,0^FH\\^FD2026-12-18^FS", zpl_top)
        self.assertIn("^FO579,8^GB202,40,40,B,0^FS\n^FO579,15^FR^A0N,26,22^FB202,1,0,C,0^FH\\^FD2026-12-18^FS", zpl_mid)
        self.assertIn("^FO579,8^GB202,40,40,B,0^FS\n^FO579,22^FR^A0N,26,22^FB202,1,0,C,0^FH\\^FD2026-12-18^FS", zpl_bot)

        # Rotated R with valign M shifts text_x symmetrically
        rot_el = {
            "id": "r_mid",
            "type": "text",
            "x": 10,
            "y": 10,
            "w": 20,
            "h": 10,
            "content": "SIDE",
            "font": "0",
            "font_height_mm": 4,
            "align": "L",
            "valign": "M",
            "max_lines": 1,
            "rotation": "R",
            "reverse": True,
        }
        zpl_rot = compile_layout_to_zpl({"elements": [rot_el]}, 100, 60, 203)
        rx = mm_to_dots(10, 203)
        ry = mm_to_dots(10, 203)
        rh = mm_to_dots(10, 203)
        rw = mm_to_dots(20, 203)
        rfh = mm_to_dots(4, 203)
        spare = rh - rfh
        expected_tx = rx + (spare - spare // 2)
        self.assertIn(f"^FO{rx},{ry}^GB{rh},{rw},{min(rh, rw)},B,0^FS\n^FO{expected_tx},{ry}^FR^A0R,", zpl_rot)

        # Invalid valign raises ValueError
        with self.assertRaises(ValueError):
            compile_layout_to_zpl({"elements": [{**base, "id": "bad", "valign": "X"}]}, 100, 60, 203)

