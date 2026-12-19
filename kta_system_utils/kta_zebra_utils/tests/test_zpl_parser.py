# Copyright (c) 2026, KTA Endustri Sistemleri San. ve Tic. Ltd. Sti. and Contributors
# See license.txt

import unittest

from kta_system_utils.kta_zebra_utils.zpl_compiler import compile_layout_to_zpl
from kta_system_utils.kta_zebra_utils.zpl_parser import parse_zpl_to_design

DEPO_GIRIS_ZPL = """ CT~~CD,~CC^~CT~
^XA
~TA000
~JSN
^LT0
^MNW
^MTD
^PON
^PMN
^LH0,0
^JMA
^PR6,6
~SD20
^JUS
^LRN
^CI27
^PA0,1,1,0
^XZ
^XA
^MMT
^LL480
^LS0
^FO16,47^GB767,0,2^FS
^FPH,2^FT35,43^A0N,39,46^FH\\^CI28^FDKTA^FS^CI27
^FT283,36^A0N,23,23^FH\\^CI28^FDDEPO MALZEME TANITIM KARTI^FS^CI27
^FT39,120^A0N,28,28^FH\\^CI28^FDPARÇA KODU^FS^CI27
^FT39,238^A0N,28,28^FH\\^CI28^FDPARÇA ADI^FS^CI27
^FT39,306^A0N,28,28^FH\\^CI28^FDMİKTAR^FS^CI27
^FT39,444^A0N,28,28^FH\\^CI28^FDTARİH^FS^CI27
^FO782,8^GB0,448,2^FS
^FO16,7^GB767,0,2^FS
^FO16,455^GB767,0,2^FS
^FO15,8^GB0,448,2^FS
^FT38,401^A0N,28,28^FH\\^CI28^FDBATCH-SUT^FS^CI27
^FT16,474^A0N,14,15^FH\\^CI28^FDForm Rev Tarihi: 01.07.2025^FS^CI27
^FT691,474^A0N,14,15^FH\\^CI28^FDPTR05/004-02^FS^CI27
^FT414,444^A0N,25,20^FH\\^CI28^FDKONTROL^FS^CI27
^FT38,348^A0N,28,28^FH\\^CI28^FDİRS NO^FS^CI27
^BY4,3,58^FT203,196^BCN,,N,N
^FH\\^FD>:{data.item_code}^FS
^FT243,119^A0N,62,66^FH\\^CI28^FD{data.item_code}^FS^CI27
^FT247,230^A0N,25,25^FH\\^CI28^FD{data.item_name}^FS^CI27
^FT247,265^A0N,25,25^FH\\^CI28^FD{data.item_group}^FS^CI27
^FT247,308^A0N,34,33^FH\\^CI28^FD{data.qty}^FS^CI27
^FT247,349^A0N,25,25^FH\\^CI28^FD{data.supplier_delivery_note}^FS^CI27
^FT474,312^A0N,34,33^FH\\^CI28^FD{data.uom}^FS^CI27
^BY1,3,52^FT252,419^BCN,,Y,Y
^FH\\^FD>:{data.sut_barcode}^FS
^FT125,441^A0N,25,25^FH\\^CI28^FD{data.gr_posting_date}^FS^CI27
^FT523,444^A0N,25,25^FH\\^CI28^FD{data.quality_ref}^FS^CI27
^PQ1,0,1,Y
^XZ
"""

IS_EMRI_ZPL = """ CT~~CD,~CC^~CT~
^XA
~TA000
~JSN
^LT0
^MNW
^MTT
^PON
^PMN
^LH0,0
^JMA
^PR6,6
~SD15
^JUS
^LRN
^CI27
^PA0,1,1,0
^XZ
^XA
^MMT
^LL1199
^LS0
^FO559,0^GB0,1199,2^FS
^FT758,25^A0R,25,30^FH\\^CI28^FDMat. Number:^FS^CI27
^FT758,437^A0R,25,30^FH\\^CI28^FDMat. Description:^FS^CI27
^FT758,926^A0R,25,30^FH\\^CI28^FDDate:^FS^CI27
^FT605,448^A0R,25,30^FH\\^CI28^FDWork Order:^FS^CI27
^FT435,16^A0R,25,30^FH\\^CI28^FDGR DATE^FS^CI27
^FT371,16^A0R,25,30^FH\\^CI28^FDGR NUMBER^FS^CI27
^FT298,16^A0R,25,30^FH\\^CI28^FDSRC^FS^CI27
^FT229,16^A0R,25,30^FH\\^CI28^FDDST^FS^CI27
^FT432,733^A0R,31,35^FH\\^CI28^FDBatch:^FS^CI27
^FT682,446^A0R,25,30^FH\\^CI28^FDMat. Index:^FS^CI27
^FT171,733^A0R,31,35^FH\\^CI28^FDSut:^FS^CI27
^FT12,1026^A0R,25,25^FH\\^CI28^FDPTR 05/005-03^FS^CI27
^FT12,8^A0R,25,25^FH\\^CI28^FDFORM REV. DATE: 01.07.2025^FS^CI27
^BY2,3,80^FT594,25^BCR,,N,N
^FH\\^FD>:{data.material_number}^FS
^FT229,595^A0R,25,30^FH\\^CI28^FD{data.stock_uom}^FS^CI27
^BY2,3,80^FT345,735^BCR,,N,N
^FH\\^FD>:{data.batch_no}^FS
^FT298,88^A0R,25,30^FH\\^CI28^FD{data.gr_source_warehouse}^FS^CI27
^FT229,88^A0R,25,30^FH\\^CI28^FD{data.to_warehouse}^FS^CI27
^FT370,193^A0R,25,30^FH\\^CI28^FD{data.gr_number}^FS^CI27
^FT435,146^A0R,25,30^FH\\^CI28^FD{data.gr_posting_date}^FS^CI27
^FT579,443^A0R,25,30^FH\\^CI28^FD{data.work_order}^FS^CI27
^FT730,437^A0R,25,30^FH\\^CI28^FD{data.material_description}^FS^CI27
^FPH,8^FT683,20^A0R,37,38^FH\\^CI28^FD{data.material_number}^FS^CI27
^FT434,832^A0R,34,38^FH\\^CI28^FD{data.batch_no}^FS^CI27
^FT641,437^A0R,37,43^FH\\^CI28^FD{data.material_index}^FS^CI27
^BY2,3,80^FT79,733^BCR,,N,N
^FH\\^FD>:{data.sut_no}^FS
^FT174,813^A0R,34,38^FH\\^CI28^FD{data.sut_no}^FS^CI27
^FT229,437^A0R,25,30^FH\\^CI28^FD{data.qty}^FS^CI27
^FT758,999^A0R,25,25^FH\\^CI28^FD{data.print_date}^FS^CI27
^PQ1,0,1,Y
^XZ
"""


class TestZplParser(unittest.TestCase):
	def test_parse_depo_giris_etiketi(self):
		parsed = parse_zpl_to_design(DEPO_GIRIS_ZPL, default_dpi=203)
		self.assertEqual(parsed["dpi"], "203")
		self.assertAlmostEqual(parsed["label_height_mm"], 60.1, delta=0.5)
		self.assertEqual(parsed["label_width_mm"], 100.0)
		self.assertEqual(parsed["print_darkness"], 20)
		self.assertEqual(parsed["print_speed"], 6)

		elements = parsed["layout"]["elements"]
		lines = [e for e in elements if e["type"] == "line"]
		texts = [e for e in elements if e["type"] == "text"]
		barcodes = [e for e in elements if e["type"] == "barcode_1d"]

		self.assertEqual(len(lines), 5)
		self.assertEqual(len(barcodes), 2)
		self.assertGreaterEqual(len(texts), 15)

		text_contents = {e["content"] for e in texts}
		self.assertIn("PARÇA KODU", text_contents)
		self.assertIn("MİKTAR", text_contents)
		self.assertIn("İRS NO", text_contents)
		self.assertIn("{data.item_code}", text_contents)

		bc_contents = [e["content"] for e in barcodes]
		self.assertEqual(bc_contents, ["{data.item_code}", "{data.sut_barcode}"])
		self.assertTrue(all(e["symbology"] == "code128" for e in barcodes))
		self.assertEqual(barcodes[0]["module_width"], 4)
		self.assertFalse(barcodes[0]["show_text"])
		self.assertEqual(barcodes[1]["module_width"], 1)
		self.assertTrue(barcodes[1]["show_text"])

		var_names = [v["name"] for v in parsed["data_sources"]["manual_variables"]]
		for expected in ("item_code", "item_name", "qty", "sut_barcode", "gr_posting_date"):
			self.assertIn(expected, var_names)

	def test_parse_is_emri_etiketi_rotated(self):
		parsed = parse_zpl_to_design(IS_EMRI_ZPL, default_dpi=203)
		self.assertAlmostEqual(parsed["label_height_mm"], 150.0, delta=0.5)
		self.assertEqual(parsed["label_width_mm"], 100.0)
		self.assertEqual(parsed["print_darkness"], 15)
		self.assertEqual(parsed["print_speed"], 6)

		elements = parsed["layout"]["elements"]
		lines = [e for e in elements if e["type"] == "line"]
		texts = [e for e in elements if e["type"] == "text"]
		barcodes = [e for e in elements if e["type"] == "barcode_1d"]

		self.assertEqual(len(lines), 1)
		self.assertEqual(len(barcodes), 3)
		self.assertTrue(all(e["rotation"] == "R" for e in texts))
		self.assertTrue(all(e["rotation"] == "R" for e in barcodes))

		var_names = [v["name"] for v in parsed["data_sources"]["manual_variables"]]
		for expected in ("material_number", "material_index", "work_order", "sut_no"):
			self.assertIn(expected, var_names)

	def test_parse_qr_datamatrix_box_image_and_roundtrip_compile(self):
		zpl = (
			"^XA^PW600^LL400^MD12^PR4"
			"^FO10,10^GB200,100,4,B,2^FS"
			"^FO20,20^FR^A0N,30,30^FB180,2,0,C,0^FH\\^FDTest\\5E1\\&Line2^FS"
			"^FO250,20^BQN,2,5^FDQA,{data.qr_val}^FS"
			"^FO350,20^BXN,4,200^FD{data.dm_val}^FS"
			"^FO20,150^GFA,4,4,2,FFFF0000^FS"
			"^XZ"
		)
		parsed = parse_zpl_to_design(zpl, default_dpi=203)
		by_type = {e["type"]: e for e in parsed["layout"]["elements"]}
		self.assertEqual(by_type["box"]["rounding"], 2)
		self.assertTrue(by_type["text"]["reverse"])
		self.assertEqual(by_type["text"]["align"], "C")
		self.assertEqual(by_type["text"]["max_lines"], 2)
		self.assertIn("Test^1\nLine2", by_type["text"]["content"])
		self.assertEqual(by_type["image"]["bytes_per_row"], 2)

		barcodes_2d = [e for e in parsed["layout"]["elements"] if e["type"] == "barcode_2d"]
		self.assertEqual(len(barcodes_2d), 2)
		self.assertEqual(barcodes_2d[0]["symbology"], "qr")
		self.assertEqual(barcodes_2d[0]["error_correction"], "Q")
		self.assertEqual(barcodes_2d[0]["content"], "{data.qr_val}")
		self.assertEqual(barcodes_2d[1]["symbology"], "datamatrix")
		self.assertEqual(barcodes_2d[1]["content"], "{data.dm_val}")

		# Roundtrip compile for all three templates
		for source in (DEPO_GIRIS_ZPL, IS_EMRI_ZPL, zpl):
			p = parse_zpl_to_design(source, default_dpi=203)
			compiled = compile_layout_to_zpl(
				p["layout"],
				width_mm=p["label_width_mm"],
				height_mm=p["label_height_mm"],
				dpi=int(p["dpi"]),
				darkness=p["print_darkness"],
				speed=p["print_speed"],
			)
			self.assertTrue(compiled.startswith("^XA\n^CI28\n"))
			self.assertTrue(compiled.endswith("^XZ"))

	def test_empty_or_non_zpl_input_returns_empty_elements(self):
		for raw in ("", "   ", "hello world"):
			parsed = parse_zpl_to_design(raw)
			self.assertEqual(parsed["layout"]["elements"], [])
			self.assertEqual(parsed["data_sources"]["manual_variables"], [])
