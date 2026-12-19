# Copyright (c) 2026, KTA Endustri Sistemleri San. ve Tic. Ltd. Sti. and Contributors
# See license.txt

import base64
import io
import json
from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase
from PIL import Image

from kta_system_utils.kta_zebra_utils import designer_api
from kta_system_utils.kta_zebra_utils.printer_manager import (
	MockZebraPrinter,
	ZebraPrinter,
	ZebraPrinterManager,
)


class TestDesignerAPI(FrappeTestCase):
	TEST_TEMPLATE = "_Test Designer API"
	TEST_PRINTER = "_Test Designer Printer"
	RESTRICTED_USER = "_zebra_designer_restricted@example.com"

	def setUp(self):
		frappe.set_user("Administrator")

	def tearDown(self):
		frappe.set_user("Administrator")
		if frappe.db.exists("KTA Zebra Templates", self.TEST_TEMPLATE):
			frappe.delete_doc("KTA Zebra Templates", self.TEST_TEMPLATE, ignore_permissions=True, force=True)
		frappe.cache().delete_value(f"kta_zebra_template_{self.TEST_TEMPLATE}")
		frappe.cache().delete_value(f"kta_zebra_template_meta_{self.TEST_TEMPLATE}")

		if frappe.db.exists("KTA Zebra Printers", self.TEST_PRINTER):
			frappe.delete_doc("KTA Zebra Printers", self.TEST_PRINTER, ignore_permissions=True, force=True)

	def _ensure_restricted_user(self):
		if not frappe.db.exists("User", self.RESTRICTED_USER):
			frappe.get_doc(
				{
					"doctype": "User",
					"email": self.RESTRICTED_USER,
					"first_name": "Designer",
					"last_name": "Restricted",
					"send_welcome_email": 0,
					"user_type": "System User",
				}
			).insert(ignore_permissions=True)
		return self.RESTRICTED_USER

	def _ensure_test_printer(self):
		if not frappe.db.exists("KTA Zebra Printers", self.TEST_PRINTER):
			frappe.get_doc(
				{
					"doctype": "KTA Zebra Printers",
					"printer_name": self.TEST_PRINTER,
					"ip": "192.0.2.50",
					"port": 9100,
				}
			).insert(ignore_permissions=True)
		return self.TEST_PRINTER

	@staticmethod
	def _make_png_data_uri(width=16, height=16):
		img = Image.new("RGB", (width, height), color=(0, 0, 0))
		buf = io.BytesIO()
		img.save(buf, format="PNG")
		b64 = base64.b64encode(buf.getvalue()).decode("ascii")
		return f"data:image/png;base64,{b64}"

	def test_non_system_manager_rejected_on_all_designer_endpoints(self):
		restricted_user = self._ensure_restricted_user()
		self.assertNotIn("System Manager", frappe.get_roles(restricted_user))

		frappe.set_user(restricted_user)

		with self.assertRaises(frappe.PermissionError):
			designer_api.list_designer_resources()

		with self.assertRaises(frappe.PermissionError):
			designer_api.get_template_design(self.TEST_TEMPLATE)

		with self.assertRaises(frappe.PermissionError):
			designer_api.save_template_design(self.TEST_TEMPLATE, {"layout": {"elements": []}})

		with self.assertRaises(frappe.PermissionError):
			designer_api.get_doctype_schema("User")

		with self.assertRaises(frappe.PermissionError):
			designer_api.preview_template_data({"primary_doctype": "User"}, docname="Administrator")

		with self.assertRaises(frappe.PermissionError):
			designer_api.convert_image_to_gfa(self._make_png_data_uri(), 10, 10)

		with self.assertRaises(frappe.PermissionError):
			designer_api.test_print_zpl(self.TEST_PRINTER, "^XA^XZ")

		with self.assertRaises(frappe.PermissionError):
			designer_api.create_visual_copy(self.TEST_TEMPLATE)

	def test_save_and_get_template_design_roundtrip(self):
		layout = {
			"elements": [
				{
					"id": "el_1",
					"type": "text",
					"x": 5,
					"y": 5,
					"w": 80,
					"h": 10,
					"rotation": "N",
					"font": "0",
					"font_height_mm": 4,
					"align": "L",
					"max_lines": 1,
					"content": "User: {data.doc.name}",
				}
			]
		}
		data_sources = {
			"primary_doctype": "User",
			"joins": [],
			"child_table": {"enabled": False},
			"computed_fields": [],
			"manual_variables": [],
		}
		payload = {
			"primary_doctype": "User",
			"label_width_mm": 80,
			"label_height_mm": 40,
			"dpi": 203,
			"print_darkness": 15,
			"print_speed": 4,
			"layout": layout,
			"data_sources_json": json.dumps(data_sources),
		}

		saved = designer_api.save_template_design(self.TEST_TEMPLATE, json.dumps(payload))
		self.assertEqual(saved["name"], self.TEST_TEMPLATE)
		self.assertIn("^XA", saved["zebra_template"])
		self.assertIn("{data.doc.name}", saved["zebra_template"])
		self.assertIn("^MD15", saved["zebra_template"])
		self.assertIn("^PR4", saved["zebra_template"])
		self.assertTrue(saved["modified"])

		doc = frappe.get_doc("KTA Zebra Templates", self.TEST_TEMPLATE)
		self.assertEqual(doc.editor_mode, "Visual")
		self.assertEqual(doc.primary_doctype, "User")

		fetched = designer_api.get_template_design(self.TEST_TEMPLATE)
		self.assertEqual(fetched["name"], self.TEST_TEMPLATE)
		self.assertEqual(fetched["editor_mode"], "Visual")
		self.assertEqual(fetched["primary_doctype"], "User")
		self.assertEqual(fetched["layout"], layout)
		self.assertEqual(fetched["data_sources"], data_sources)

		resources = designer_api.list_designer_resources()
		self.assertIn("templates", resources)
		self.assertIn("printers", resources)
		self.assertTrue(
			any(t["name"] == self.TEST_TEMPLATE and t["editor_mode"] == "Visual" for t in resources["templates"])
		)

		schema = designer_api.get_doctype_schema("User")
		self.assertEqual(schema["doctype"], "User")
		self.assertTrue(any(f["fieldname"] == "roles" for f in schema["table_fields"]))

		# Update existing template with new dimensions and empty darkness/speed
		updated = designer_api.save_template_design(
			self.TEST_TEMPLATE,
			{
				"label_width_mm": 100,
				"label_height_mm": 50,
				"dpi": 300,
				"print_darkness": None,
				"print_speed": None,
				"layout": layout,
				"data_sources": data_sources,
			},
		)
		self.assertEqual(updated["name"], self.TEST_TEMPLATE)
		self.assertNotIn("^MD", updated["zebra_template"])
		self.assertNotIn("^PR", updated["zebra_template"])

		# Conflicting primary_doctype between payload and data_sources raises ValidationError
		with self.assertRaises(frappe.ValidationError):
			designer_api.save_template_design(
				self.TEST_TEMPLATE,
				{
					"primary_doctype": "User",
					"layout": layout,
					"data_sources": {"primary_doctype": "Role"},
				},
			)

		# Invalid / non-existent primary_doctype raises ValidationError
		with self.assertRaises(frappe.ValidationError):
			designer_api.save_template_design(
				self.TEST_TEMPLATE,
				{
					"primary_doctype": "__NonExistentDocType__",
					"layout": layout,
					"data_sources": {},
				},
			)

		# Read permission check is enforced on get_template_design and get_list is used in list_designer_resources
		with patch.object(frappe.model.document.Document, "check_permission", side_effect=frappe.PermissionError):
			with self.assertRaises(frappe.PermissionError):
				designer_api.get_template_design(self.TEST_TEMPLATE)

		with patch("kta_system_utils.kta_zebra_utils.designer_api.frappe.get_list", wraps=frappe.get_list) as mock_get_list:
			designer_api.list_designer_resources()
			self.assertEqual(mock_get_list.call_count, 2)

	def test_preview_template_data_returns_context_and_row_count(self):
		ds = {
			"primary_doctype": "User",
			"child_table": {
				"enabled": True,
				"source_alias": "doc",
				"fieldname": "roles",
				"alias": "row",
			},
		}
		res = designer_api.preview_template_data(json.dumps(ds), docname="Administrator", row_index=0)
		self.assertEqual(res["context"]["doc"]["name"], "Administrator")
		self.assertGreaterEqual(res["row_count"], 1)
		self.assertEqual(res["row_index"], 0)
		self.assertIn("row", res["context"])

		clamped = designer_api.preview_template_data(ds, docname="Administrator", row_index=9999)
		self.assertEqual(clamped["row_index"], res["row_count"] - 1)
		self.assertEqual(clamped["row_count"], res["row_count"])

		clamped_neg = designer_api.preview_template_data(ds, docname="Administrator", row_index=-5)
		self.assertEqual(clamped_neg["row_index"], 0)

		single = designer_api.preview_template_data(
			{"primary_doctype": "User", "child_table": {"enabled": False}},
			docname="Administrator",
			row_index=5,
		)
		self.assertEqual(single["context"]["doc"]["name"], "Administrator")
		self.assertEqual(single["row_count"], 1)
		self.assertEqual(single["row_index"], 0)

	def test_convert_image_to_gfa_accepts_png_and_rejects_oversized_or_corrupt(self):
		res = designer_api.convert_image_to_gfa(
			self._make_png_data_uri(16, 16),
			width_mm=10,
			height_mm=10,
			dpi=203,
			threshold=128,
			dither=0,
		)
		self.assertIn("gfa_data", res)
		self.assertGreater(res["total_bytes"], 0)
		self.assertTrue(res["preview_png_base64"].startswith("data:image/png;base64,"))

		oversized_b64 = base64.b64encode(b"\x00" * (2 * 1024 * 1024 + 1)).decode("ascii")
		with self.assertRaises(frappe.ValidationError):
			designer_api.convert_image_to_gfa(oversized_b64, width_mm=10, height_mm=10, dpi=203)

		with self.assertRaises(frappe.ValidationError):
			designer_api.convert_image_to_gfa("!!!not-valid-base64!!!", width_mm=10, height_mm=10, dpi=203)

		with self.assertRaises(frappe.ValidationError):
			designer_api.convert_image_to_gfa(
				base64.b64encode(b"not-an-image").decode("ascii"),
				width_mm=10,
				height_mm=10,
				dpi=203,
			)

		png_uri = self._make_png_data_uri(16, 16)
		for bad_w, bad_h, bad_dpi in (
			(10000, 10, 203),
			(10, 10000, 203),
			(10, 10, 1200),
			(10, 10, 0),
		):
			with self.assertRaises(frappe.ValidationError):
				designer_api.convert_image_to_gfa(png_uri, width_mm=bad_w, height_mm=bad_h, dpi=bad_dpi)

	def test_test_print_zpl_checks_printer_permission_and_sends_zpl(self):
		printer_name = self._ensure_test_printer()
		zpl = "^XA^FO20,20^A0N,30,30^FDTest^FS^XZ"

		with (
			patch.object(ZebraPrinterManager, "_user_can_print", return_value=False) as mock_perm,
			patch.object(MockZebraPrinter, "send") as mock_mock_send,
			patch.object(ZebraPrinter, "send") as mock_live_send,
		):
			with self.assertRaises(frappe.PermissionError):
				designer_api.test_print_zpl(printer_name, zpl)
			mock_perm.assert_called_once_with("Administrator", printer_name)
			mock_mock_send.assert_not_called()
			mock_live_send.assert_not_called()

		# Mock mode (frappe.flags.in_test=True): routes through MockZebraPrinter.send
		with (
			patch.object(ZebraPrinterManager, "_user_can_print", return_value=True) as mock_perm,
			patch.object(MockZebraPrinter, "send", return_value=None) as mock_mock_send,
			patch.object(ZebraPrinter, "send") as mock_live_send,
		):
			res = designer_api.test_print_zpl(printer_name, zpl)
			mock_perm.assert_called_once_with("Administrator", printer_name)
			mock_mock_send.assert_called_once_with(zpl)
			mock_live_send.assert_not_called()
			self.assertEqual(res, {"status": "ok", "printer": printer_name})

		with (
			patch.object(ZebraPrinterManager, "_user_can_print", return_value=True),
			patch.object(MockZebraPrinter, "send", return_value={"status": "error", "message": "Mock failure"}),
		):
			err_res = designer_api.test_print_zpl(printer_name, zpl)
			self.assertEqual(err_res["status"], "error")
			self.assertEqual(err_res["printer"], printer_name)
			self.assertIn("Mock failure", err_res["message"])

		# Live mode (in_test=False and use_mock_zebra_printer=False): routes through ZebraPrinter.send
		orig_in_test = frappe.flags.in_test
		try:
			frappe.flags.in_test = False
			with (
				patch.dict(frappe.conf, {"use_mock_zebra_printer": False}),
				patch.object(ZebraPrinterManager, "_user_can_print", return_value=True) as mock_perm,
				patch.object(ZebraPrinter, "send", return_value=None) as mock_live_send,
			):
				res = designer_api.test_print_zpl(printer_name, zpl)
				mock_perm.assert_called_once_with("Administrator", printer_name)
				mock_live_send.assert_called_once_with(zpl)
				self.assertEqual(res, {"status": "ok", "printer": printer_name})

			with (
				patch.dict(frappe.conf, {"use_mock_zebra_printer": False}),
				patch.object(ZebraPrinterManager, "_user_can_print", return_value=True),
				patch.object(ZebraPrinter, "send", return_value={"status": "error", "message": "TCP timeout"}),
			):
				err_res = designer_api.test_print_zpl(printer_name, zpl)
				self.assertEqual(err_res["status"], "error")
				self.assertEqual(err_res["printer"], printer_name)
				self.assertIn("TCP timeout", err_res["message"])
		finally:
			frappe.flags.in_test = orig_in_test

	def test_create_visual_copy_and_get_template_design_import_raw_zpl(self):
		raw_name = "_Test Raw Source Import"
		copy_name = None
		try:
			raw_zpl = (
				"^XA^LL480^PR6,6~SD20"
				"^FO16,47^GB767,0,2^FS"
				"^FT39,120^A0N,28,28^FH\\^CI28^FDPARÇA KODU^FS^CI27"
				"^BY4,3,58^FT203,196^BCN,,N,N\n^FH\\^FD>:{data.item_code}^FS"
				"^XZ"
			)
			frappe.get_doc(
				{
					"doctype": "KTA Zebra Templates",
					"doctype_name": raw_name,
					"editor_mode": "Raw ZPL",
					"zebra_template": raw_zpl,
				}
			).insert(ignore_permissions=True)

			# Opening the Raw ZPL record directly auto-imports layout & manual_variables
			opened = designer_api.get_template_design(raw_name)
			self.assertTrue(opened["imported_from_raw"])
			self.assertEqual(len(opened["layout"]["elements"]), 3)
			self.assertAlmostEqual(opened["label_height_mm"], 60.1, delta=0.5)
			self.assertEqual(opened["print_darkness"], 20)
			self.assertEqual(opened["print_speed"], 6)
			self.assertEqual(
				[v["name"] for v in opened["data_sources"]["manual_variables"]],
				["item_code"],
			)

			# Creating a visual copy persists the imported layout_json & data_sources_json
			created = designer_api.create_visual_copy(raw_name)
			copy_name = created["name"]
			copy_doc = frappe.get_doc("KTA Zebra Templates", copy_name)
			self.assertEqual(copy_doc.editor_mode, "Visual")
			self.assertTrue(copy_doc.layout_json)
			copy_layout = json.loads(copy_doc.layout_json)
			self.assertEqual(len(copy_layout["elements"]), 3)
			reopened = designer_api.get_template_design(copy_name)
			self.assertFalse(reopened["imported_from_raw"])
			self.assertEqual(len(reopened["layout"]["elements"]), 3)
		finally:
			for n in (copy_name, raw_name):
				if n and frappe.db.exists("KTA Zebra Templates", n):
					frappe.delete_doc("KTA Zebra Templates", n, force=True)
