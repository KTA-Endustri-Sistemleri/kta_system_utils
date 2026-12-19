# Copyright (c) 2025, Framras AS and Contributors
# See license.txt

import json
import frappe
from frappe.tests.utils import FrappeTestCase


class TestKTAZebraTemplates(FrappeTestCase):
	def tearDown(self):
		for name in (
			"_Test Raw ZPL",
			"_Test Visual ZPL",
			"_Test Big Logo ZPL",
			"_Test Invalid Bounds",
		):
			if frappe.db.exists("KTA Zebra Templates", name):
				frappe.delete_doc("KTA Zebra Templates", name, force=True)

	def test_raw_zpl_mode_is_default_and_preserved(self):
		doc = frappe.get_doc({
			"doctype": "KTA Zebra Templates",
			"doctype_name": "_Test Raw ZPL",
			"zebra_template": "^XA^FD{data.item_code}^FS^XZ",
		}).insert(ignore_permissions=True)
		self.assertEqual(doc.editor_mode, "Raw ZPL")
		self.assertEqual(doc.zebra_template, "^XA^FD{data.item_code}^FS^XZ")

	def test_visual_mode_compiles_layout_json_into_zebra_template_and_clears_cache(self):
		layout = {
			"elements": [
				{
					"id": "t1",
					"type": "text",
					"x": 5,
					"y": 5,
					"w": 40,
					"h": 6,
					"content": "{data.doc.name}",
				}
			]
		}
		frappe.cache().set_value("kta_zebra_template__Test Visual ZPL", "STALE")
		frappe.cache().set_value("kta_zebra_template_meta__Test Visual ZPL", "STALE")
		doc = frappe.get_doc({
			"doctype": "KTA Zebra Templates",
			"doctype_name": "_Test Visual ZPL",
			"editor_mode": "Visual",
			"label_width_mm": 80,
			"label_height_mm": 40,
			"dpi": "203",
			"layout_json": json.dumps(layout),
		}).insert(ignore_permissions=True)
		self.assertIn("^CI28", doc.zebra_template)
		self.assertIn("{data.doc.name}", doc.zebra_template)
		self.assertIsNone(frappe.cache().get_value("kta_zebra_template__Test Visual ZPL"))
		self.assertIsNone(frappe.cache().get_value("kta_zebra_template_meta__Test Visual ZPL"))

	def test_zebra_template_long_text_stores_over_65kb(self):
		big_payload = "^XA^GFA,70000,70000,100," + ("F" * 70000) + "^FS^XZ"
		doc = frappe.get_doc({
			"doctype": "KTA Zebra Templates",
			"doctype_name": "_Test Big Logo ZPL",
			"editor_mode": "Raw ZPL",
			"zebra_template": big_payload,
		}).insert(ignore_permissions=True)
		reloaded = frappe.get_doc("KTA Zebra Templates", doc.name)
		self.assertEqual(len(reloaded.zebra_template), len(big_payload))

	def test_validate_rejects_invalid_bounds_and_malformed_layout_json(self):
		with self.assertRaises(frappe.ValidationError):
			frappe.get_doc({
				"doctype": "KTA Zebra Templates",
				"doctype_name": "_Test Invalid Bounds",
				"editor_mode": "Visual",
				"label_width_mm": 0,
				"label_height_mm": 50,
				"dpi": "203",
			}).insert(ignore_permissions=True)

		with self.assertRaises(frappe.ValidationError):
			frappe.get_doc({
				"doctype": "KTA Zebra Templates",
				"doctype_name": "_Test Invalid Bounds",
				"label_width_mm": 100,
				"label_height_mm": -10,
				"dpi": "203",
			}).insert(ignore_permissions=True)

		with self.assertRaises(frappe.ValidationError):
			frappe.get_doc({
				"doctype": "KTA Zebra Templates",
				"doctype_name": "_Test Invalid Bounds",
				"label_width_mm": 100,
				"label_height_mm": 50,
				"dpi": "600",
			}).insert(ignore_permissions=True)

		with self.assertRaises(frappe.ValidationError):
			frappe.get_doc({
				"doctype": "KTA Zebra Templates",
				"doctype_name": "_Test Invalid Bounds",
				"print_darkness": 35,
			}).insert(ignore_permissions=True)

		with self.assertRaises(frappe.ValidationError):
			frappe.get_doc({
				"doctype": "KTA Zebra Templates",
				"doctype_name": "_Test Invalid Bounds",
				"print_speed": 1,
			}).insert(ignore_permissions=True)

		with self.assertRaises(frappe.ValidationError):
			frappe.get_doc({
				"doctype": "KTA Zebra Templates",
				"doctype_name": "_Test Invalid Bounds",
				"editor_mode": "Visual",
				"layout_json": "{not valid json",
			}).insert(ignore_permissions=True)

	def test_visual_reload_save_with_optional_int_defaults_and_explicit_darkness_speed(self):
		layout = {
			"elements": [
				{
					"id": "t1",
					"type": "text",
					"x": 5,
					"y": 5,
					"w": 40,
					"h": 6,
					"content": "Hello",
				}
			]
		}
		doc = frappe.get_doc({
			"doctype": "KTA Zebra Templates",
			"doctype_name": "_Test Visual ZPL",
			"editor_mode": "Visual",
			"layout_json": json.dumps(layout),
		}).insert(ignore_permissions=True)
		self.assertNotIn("^MD", doc.zebra_template)
		self.assertNotIn("^PR", doc.zebra_template)

		# Reload from DB (where unset Int fields become 0) and re-save
		reloaded = frappe.get_doc("KTA Zebra Templates", doc.name)
		reloaded.save(ignore_permissions=True)
		self.assertNotIn("^MD", reloaded.zebra_template)
		self.assertNotIn("^PR", reloaded.zebra_template)

		# Explicit darkness and speed are compiled into ^MD / ^PR
		reloaded.print_darkness = 15
		reloaded.print_speed = 6
		reloaded.save(ignore_permissions=True)
		self.assertIn("^MD15", reloaded.zebra_template)
		self.assertIn("^PR6", reloaded.zebra_template)

		# Raw ZPL mode preserves zebra_template even if layout_json is present
		reloaded.editor_mode = "Raw ZPL"
		reloaded.zebra_template = "^XA^FDRAW^FS^XZ"
		reloaded.save(ignore_permissions=True)
		self.assertEqual(reloaded.zebra_template, "^XA^FDRAW^FS^XZ")

	def test_raw_zpl_pre_migration_row_saves_with_zero_dims_and_null_dpi(self):
		doc = frappe.get_doc({
			"doctype": "KTA Zebra Templates",
			"doctype_name": "_Test Raw ZPL",
			"editor_mode": "Raw ZPL",
			"zebra_template": "^XA^FDLEGACY^FS^XZ",
		}).insert(ignore_permissions=True)

		# Simulate MariaDB defaults for newly added columns on pre-existing rows
		frappe.db.set_value(
			"KTA Zebra Templates",
			doc.name,
			{"label_width_mm": 0, "label_height_mm": 0, "dpi": None},
			update_modified=False,
		)

		reloaded = frappe.get_doc("KTA Zebra Templates", doc.name)
		self.assertEqual(reloaded.editor_mode, "Raw ZPL")
		self.assertEqual(reloaded.label_width_mm, 0)
		self.assertEqual(reloaded.label_height_mm, 0)
		self.assertIsNone(reloaded.dpi)

		reloaded.zebra_template = "^XA^FDLEGACY_UPDATED^FS^XZ"
		reloaded.save(ignore_permissions=True)
		self.assertEqual(reloaded.zebra_template, "^XA^FDLEGACY_UPDATED^FS^XZ")

