# Copyright (c) 2026, KTA Endustri Sistemleri San. ve Tic. Ltd. Sti. and Contributors
# See license.txt

import json
from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase

from kta_system_utils.kta_zebra_utils.data_resolver import (
	ALLOWED_OPERATORS,
	MAX_JOINS,
	MAX_LOOKUP_LIMIT,
	RESERVED_ALIASES,
	_get_by_path,
	get_doctype_schema,
	render_zpl_with_context,
	resolve_context,
	validate_data_sources,
)
from kta_system_utils.kta_zebra_utils.printer_manager import (
	CleanDataWrapper,
	ZebraPrinterManager,
)
from kta_system_utils.kta_zebra_utils.zpl_compiler import compile_layout_to_zpl


class TestDataResolver(FrappeTestCase):
	def tearDown(self):
		frappe.set_user("Administrator")
		for tpl_name in (
			"_Test Raw Format Data",
			"_Test Perm Template",
			"_Test Render Visual Template",
			"_Test Render Child Template",
		):
			if frappe.db.exists("KTA Zebra Templates", tpl_name):
				frappe.delete_doc("KTA Zebra Templates", tpl_name, ignore_permissions=True, force=True)
			frappe.cache().delete_value(f"kta_zebra_template_{tpl_name}")
			frappe.cache().delete_value(f"kta_zebra_template_meta_{tpl_name}")

	def _create_template(self, name, **kwargs):
		if frappe.db.exists("KTA Zebra Templates", name):
			frappe.delete_doc("KTA Zebra Templates", name, ignore_permissions=True, force=True)
		doc_data = {
			"doctype": "KTA Zebra Templates",
			"doctype_name": name,
			"editor_mode": "Raw ZPL",
			"label_width_mm": 100,
			"label_height_mm": 50,
			"dpi": "203",
		}
		doc_data.update(kwargs)
		return frappe.get_doc(doc_data).insert(ignore_permissions=True)

	def test_clean_data_wrapper_supports_flat_and_nested_dicts_and_missing_keys(self):
		wrapper = CleanDataWrapper(
			{
				"item_code": "KTA-001",
				"doc": {"name": "DOC-1", "items": ["a", "b"]},
				"bom": {},
				"none_val": None,
			}
		)
		self.assertEqual(wrapper.item_code, "KTA-001")
		self.assertEqual(wrapper.doc.name, "DOC-1")
		self.assertEqual(wrapper.doc.items, ["a", "b"])
		# Missing key named "items" on a dict must return "", not dict.items method
		self.assertEqual(wrapper.bom.items, "")
		self.assertEqual(wrapper.bom.missing, "")
		self.assertEqual(wrapper.none_val, "")
		self.assertEqual(wrapper.nonexistent.deep, "")

		# Document wrapping
		user_doc = frappe.get_doc("User", "Administrator")
		doc_wrapper = CleanDataWrapper({"doc": user_doc})
		self.assertEqual(doc_wrapper.doc.name, "Administrator")
		self.assertEqual(doc_wrapper.doc.definitely_missing_field, "")

		tpl = self._create_template(
			"_Test Raw Format Data",
			editor_mode="Raw ZPL",
			zebra_template="^XA^FD{data.item_code}|{data.doc.name}|{data.bom.missing}|{data.raw_val}^FS^XZ",
		)
		payload = {
			"item_code": "ITEM-42",
			"doc": {"name": "WO-99"},
			"bom": {},
			"raw_val": "A^B~C\\D",
		}
		out = ZebraPrinterManager.format_data(tpl.name, payload)
		self.assertEqual(out, "^XA^FDITEM-42|WO-99||A^B~C\\D^FS^XZ")

		# Second call uses cache and performs zero DB document fetches
		with patch("kta_system_utils.kta_zebra_utils.printer_manager.frappe.get_doc") as mock_get_doc:
			out_cached = ZebraPrinterManager.format_data(tpl.name, payload)
		mock_get_doc.assert_not_called()
		self.assertEqual(out_cached, out)

	def test_validate_data_sources_rejects_cycles_unknown_alias_reserved_alias_and_over_15_joins(self):
		self.assertEqual(MAX_JOINS, 15)
		self.assertEqual(ALLOWED_OPERATORS, {"=", "!=", "like", "in"})
		self.assertEqual(RESERVED_ALIASES, {"doc", "row", "sys", "calc"})

		# Cycle: a -> b, b -> a
		with self.assertRaises(frappe.ValidationError):
			validate_data_sources(
				{
					"primary_doctype": "User",
					"joins": [
						{"alias": "a", "type": "link", "source_alias": "b", "source_field": "owner", "target_doctype": "User"},
						{"alias": "b", "type": "link", "source_alias": "a", "source_field": "owner", "target_doctype": "User"},
					],
				}
			)

		# Unknown source_alias
		with self.assertRaises(frappe.ValidationError):
			validate_data_sources(
				{
					"primary_doctype": "User",
					"joins": [
						{"alias": "a", "type": "link", "source_alias": "unknown_alias", "source_field": "owner", "target_doctype": "User"},
					],
				}
			)

		# Forward reference / not-yet-defined source_alias (acyclic)
		with self.assertRaises(frappe.ValidationError):
			validate_data_sources(
				{
					"primary_doctype": "User",
					"joins": [
						{"alias": "a", "type": "link", "source_alias": "b", "source_field": "owner", "target_doctype": "User"},
						{"alias": "b", "type": "link", "source_alias": "doc", "source_field": "owner", "target_doctype": "User"},
					],
				}
			)

		# Reserved aliases
		for reserved in RESERVED_ALIASES:
			with self.assertRaises(frappe.ValidationError):
				validate_data_sources(
					{
						"primary_doctype": "User",
						"joins": [
							{"alias": reserved, "type": "link", "source_alias": "doc", "source_field": "owner", "target_doctype": "User"},
						],
					}
				)

		# 15 joins allowed, 16 joins rejected
		fifteen_joins = [
			{"alias": f"j{i}", "type": "link", "source_alias": "doc", "source_field": "owner", "target_doctype": "User"}
			for i in range(15)
		]
		validated = validate_data_sources({"primary_doctype": "User", "joins": fifteen_joins})
		self.assertEqual(len(validated["joins"]), 15)

		sixteen_joins = fifteen_joins + [
			{"alias": "j15", "type": "link", "source_alias": "doc", "source_field": "owner", "target_doctype": "User"}
		]
		with self.assertRaises(frappe.ValidationError):
			validate_data_sources({"primary_doctype": "User", "joins": sixteen_joins})

		# Disallowed filter operators
		for bad_op in ("sql", "regex"):
			with self.assertRaises(frappe.ValidationError):
				validate_data_sources(
					{
						"primary_doctype": "User",
						"joins": [
							{
								"alias": "lk",
								"type": "lookup",
								"target_doctype": "Role",
								"filters": [{"field": "name", "operator": bad_op, "value_source": "literal", "value": "System Manager"}],
							}
						],
					}
				)

	def test_resolve_link_lookup_child_table_sys_and_computed_fields(self):
		data_sources = {
			"primary_doctype": "User",
			"joins": [
				{
					"alias": "first_role_row",
					"type": "lookup",
					"target_doctype": "Has Role",
					"filters": [
						{"field": "parent", "operator": "=", "value_source": "field", "value": "doc.name"},
						{"field": "parenttype", "operator": "=", "value_source": "literal", "value": "User"},
					],
					"order_by": "idx asc",
					"limit": 1,
				},
				{
					"alias": "role_doc",
					"type": "link",
					"source_alias": "first_role_row",
					"source_field": "role",
					"target_doctype": "Role",
				},
			],
			"child_table": {
				"enabled": True,
				"source_alias": "doc",
				"fieldname": "roles",
				"alias": "row",
			},
			"computed_fields": [
				{"alias": "summary", "type": "template", "expression": "{doc.name}:{role_doc.name}:{row.role}"},
				{"alias": "qty_tr", "type": "format_qty", "source_field": "sample_qty"},
				{"alias": "created_tr", "type": "format_date", "source_field": "doc.creation"},
				{"alias": "role_upper", "type": "uppercase", "source_field": "role_doc.name"},
				{"alias": "role_lower", "type": "lowercase", "source_field": "role_doc.name"},
				{"alias": "name_short", "type": "truncate", "source_field": "doc.name", "length": 5},
			],
		}

		single = resolve_context(data_sources, docname="Administrator", row_index=0, extra_data={"sample_qty": 12.5})
		self.assertIsInstance(single, dict)
		self.assertEqual(single["doc"]["name"], "Administrator")
		self.assertTrue(single["first_role_row"].get("role"))
		self.assertEqual(single["role_doc"]["name"], single["first_role_row"]["role"])
		self.assertEqual(single["row"]["role"], single["first_role_row"]["role"])
		self.assertIn("print_date", single["sys"])
		self.assertIn("print_date_iso", single["sys"])
		self.assertIn("print_time", single["sys"])
		self.assertEqual(single["sys"]["current_user"], frappe.session.user)
		self.assertTrue(single["sys"]["current_user_fullname"])

		expected_role = single["role_doc"]["name"]
		self.assertEqual(single["calc"]["summary"], f"Administrator:{expected_role}:{single['row']['role']}")
		self.assertEqual(single["calc"]["qty_tr"], ZebraPrinterManager.format_qty(12.5))
		self.assertRegex(single["calc"]["created_tr"], r"^\d{2}\.\d{2}\.\d{4}$")
		self.assertEqual(single["calc"]["role_upper"], expected_role.upper())
		self.assertEqual(single["calc"]["role_lower"], expected_role.lower())
		self.assertEqual(single["calc"]["name_short"], "Admin")

		all_rows = resolve_context(data_sources, docname="Administrator", row_index=None, extra_data={"sample_qty": 3})
		self.assertIsInstance(all_rows, list)
		admin_roles = frappe.get_doc("User", "Administrator").roles
		self.assertEqual(len(all_rows), len(admin_roles))
		self.assertEqual(all_rows[0]["row"]["role"], admin_roles[0].role)

		schema = get_doctype_schema("User")
		self.assertEqual(schema["doctype"], "User")
		fieldnames = {f["fieldname"] for f in schema["fields"]}
		self.assertTrue({"name", "creation", "modified", "owner"}.issubset(fieldnames))
		table_names = {f["fieldname"] for f in schema["table_fields"]}
		self.assertIn("roles", table_names)
		layout_types = {"Section Break", "Column Break", "Tab Break", "HTML", "Button"}
		self.assertFalse(any(f["fieldtype"] in layout_types for f in schema["fields"]))

	def test_null_link_and_empty_lookup_yield_empty_string_not_error(self):
		data_sources = {
			"primary_doctype": "User",
			"joins": [
				{
					"alias": "missing_role_row",
					"type": "lookup",
					"target_doctype": "Role",
					"filters": [
						{"field": "name", "operator": "=", "value_source": "literal", "value": "__NONEXISTENT_ZEBRA_ROLE__"},
					],
					"limit": 1,
				},
				{
					"alias": "bom",
					"type": "link",
					"source_alias": "missing_role_row",
					"source_field": "name",
					"target_doctype": "Role",
				},
			],
		}
		ctx = resolve_context(data_sources, docname="Administrator")
		self.assertEqual(ctx["missing_role_row"], {})
		self.assertEqual(ctx["bom"], {})
		self.assertEqual("{data.bom.custom_field}".format(data=CleanDataWrapper(ctx)), "")
		self.assertEqual(render_zpl_with_context("^XA^FH\\^FD{data.bom.custom_field}^FS^XZ", ctx), "^XA^FH\\^FD^FS^XZ")

	def test_permission_enforcement_fail_closed_and_ignore_permissions_override(self):
		test_user = "_zebra_perm_test@example.com"
		if not frappe.db.exists("User", test_user):
			frappe.get_doc(
				{
					"doctype": "User",
					"email": test_user,
					"first_name": "Zebra",
					"last_name": "Restricted",
					"send_welcome_email": 0,
					"user_type": "System User",
				}
			).insert(ignore_permissions=True)

		data_sources = {
			"primary_doctype": "User",
			"joins": [
				{
					"alias": "role_lookup",
					"type": "lookup",
					"target_doctype": "Role",
					"filters": [{"field": "name", "operator": "=", "value_source": "literal", "value": "System Manager"}],
					"limit": 1,
				}
			],
		}
		tpl = self._create_template(
			"_Test Perm Template",
			editor_mode="Visual",
			primary_doctype="User",
			data_sources_json=json.dumps(data_sources),
			zebra_template="^XA^FH\\^FD{data.doc.name}^FS^XZ",
		)

		frappe.set_user(test_user)
		# Primary doc read denied -> fail closed
		with self.assertRaises(frappe.PermissionError):
			ZebraPrinterManager.resolve_template_data(tpl.name, docname="Administrator", ignore_permissions=False)

		# Primary allowed, joined/lookup target denied -> fail closed
		def selective_has_perm(doctype=None, ptype="read", doc=None, user=None, throw=False, **kwargs):
			if doctype == "Role":
				if throw:
					frappe.throw("No permission for Role", frappe.PermissionError)
				return False
			return True

		with patch("kta_system_utils.kta_zebra_utils.data_resolver.frappe.has_permission", side_effect=selective_has_perm):
			with self.assertRaises(frappe.PermissionError):
				ZebraPrinterManager.resolve_template_data(tpl.name, docname="Administrator", ignore_permissions=False)

		# Explicit ignore_permissions=True succeeds while still reading KTA Zebra Templates with ignore_permissions=True
		ctx = ZebraPrinterManager.resolve_template_data(tpl.name, docname="Administrator", ignore_permissions=True)
		self.assertEqual(ctx["doc"]["name"], "Administrator")
		self.assertEqual(ctx["role_lookup"]["name"], "System Manager")

		# get_doctype_schema also fails closed for unauthorized user
		with self.assertRaises(frappe.PermissionError):
			get_doctype_schema("Role")

	def test_render_template_sanitizes_dynamic_zpl_and_prevents_double_format_on_braces(self):
		layout = {
			"elements": [
				{
					"id": "t1",
					"type": "text",
					"x": 2,
					"y": 2,
					"w": 80,
					"h": 10,
					"content": "TAG {lbl}: {data.val}",
				},
				{
					"id": "b1",
					"type": "barcode_1d",
					"x": 2,
					"y": 15,
					"w": 60,
					"h": 12,
					"symbology": "code128",
					"content": "{data.val}",
				},
				{
					"id": "q1",
					"type": "barcode_2d",
					"x": 70,
					"y": 15,
					"w": 20,
					"h": 20,
					"symbology": "qr",
					"content": "{data.val}",
				},
			]
		}
		compiled = compile_layout_to_zpl(layout, width_mm=100, height_mm=50, dpi=203)
		rendered = render_zpl_with_context(compiled, {"val": "Part ^1 ~{evil}"}, sanitize_dynamic=True)
		self.assertIn("^FH\\^FDTAG {lbl}: Part \\5E1 \\7E{evil}^FS", rendered)
		self.assertIn("^BCN,96,Y,N,N^FDPart 1 {evil}^FS", rendered)
		self.assertIn("^BQN,2,4^FDMA,Part 1 {evil}^FS", rendered)

		# Verify render_template end-to-end with manual variables and extra_data containing braces/control chars
		tpl = self._create_template(
			"_Test Render Visual Template",
			editor_mode="Visual",
			layout_json=json.dumps(layout),
			data_sources_json=json.dumps(
				{
					"primary_doctype": "",
					"manual_variables": [{"name": "val", "label": "Val", "sample": "Part ^1 ~{evil}"}],
				}
			),
		)
		rendered_via_mgr = ZebraPrinterManager.render_template(tpl.name)
		self.assertIn("^FH\\^FDTAG {lbl}: Part \\5E1 \\7E{evil}^FS", rendered_via_mgr)
		self.assertIn("^BCN,96,Y,N,N^FDPart 1 {evil}^FS", rendered_via_mgr)

		# Verify newline & backslash escaping in text vs newline stripping in barcode
		rendered_nl = render_zpl_with_context(
			"^XA^FH\\^FD{data.v}^FS^BCN,50,Y,N,N^FD{data.v}^FS^XZ",
			{"v": "A\\B\r\n^~C"},
		)
		self.assertIn("^FH\\^FDA\\5CB\\&\\5E\\7EC^FS", rendered_nl)
		self.assertIn("^BCN,50,Y,N,N^FDA\\BC^FS", rendered_nl)

		# Child table render_template returns list[str]
		child_tpl = self._create_template(
			"_Test Render Child Template",
			editor_mode="Visual",
			primary_doctype="User",
			layout_json=json.dumps(
				{
					"elements": [
						{"id": "c1", "type": "text", "x": 2, "y": 2, "w": 60, "h": 8, "content": "{data.row.role}"}
					]
				}
			),
			data_sources_json=json.dumps(
				{
					"primary_doctype": "User",
					"child_table": {"enabled": True, "source_alias": "doc", "fieldname": "roles", "alias": "row"},
				}
			),
		)
		zpl_list = ZebraPrinterManager.render_template(child_tpl.name, docname="Administrator")
		admin_roles = frappe.get_doc("User", "Administrator").roles
		self.assertIsInstance(zpl_list, list)
		self.assertEqual(len(zpl_list), len(admin_roles))
		self.assertIn(admin_roles[0].role, zpl_list[0])

	def test_manual_variables_mode_resolves_sample_values(self):
		data_sources = {
			"primary_doctype": "",
			"manual_variables": [{"name": "item_code", "label": "Item Code", "sample": "KTA-1"}],
			"computed_fields": [{"alias": "lower_code", "type": "lowercase", "source_field": "item_code"}],
		}
		ctx = resolve_context(data_sources)
		self.assertEqual(ctx["item_code"], "KTA-1")
		self.assertIn("sys", ctx)
		self.assertIn("print_date", ctx["sys"])
		self.assertEqual(ctx["calc"], {"lower_code": "kta-1"})

		ctx_override = resolve_context(data_sources, extra_data={"item_code": "KTA-2"})
		self.assertEqual(ctx_override["item_code"], "KTA-2")
		self.assertEqual(ctx_override["calc"], {"lower_code": "kta-2"})

	def _ensure_restricted_user(self, email="_zebra_perm_test@example.com"):
		if not frappe.db.exists("User", email):
			frappe.get_doc(
				{
					"doctype": "User",
					"email": email,
					"first_name": "Zebra",
					"last_name": "Restricted",
					"send_welcome_email": 0,
					"user_type": "System User",
				}
			).insert(ignore_permissions=True)
		return email

	def test_child_table_lookup_and_link_permission_and_permlevel_filtering(self):
		test_user = self._ensure_restricted_user()
		admin_role_row = frappe.get_doc("User", "Administrator").roles[0]

		# Pre-primary check prevents DoesNotExistError oracle on unauthorized user
		frappe.set_user(test_user)
		with self.assertRaises(frappe.PermissionError):
			resolve_context({"primary_doctype": "Role"}, docname="__NONEXISTENT_ORACLE__", ignore_permissions=False)

		# Child lookup with NO parenttype/parent fails closed for non-Admin
		with self.assertRaises(frappe.PermissionError):
			resolve_context(
				{
					"primary_doctype": "User",
					"joins": [
						{
							"alias": "hr",
							"type": "lookup",
							"target_doctype": "Has Role",
							"filters": [{"field": "role", "operator": "=", "value_source": "literal", "value": "System Manager"}],
						}
					],
				},
				docname=test_user,
				ignore_permissions=False,
			)

		# Simulate user with DocType-level read on User, denied doc-level read on Administrator
		def deny_admin_doc(doctype=None, ptype="read", doc=None, user=None, throw=False, parent_doctype=None, **kwargs):
			doc_name = doc.name if hasattr(doc, "name") else doc
			if doctype == "User" and doc_name == "Administrator":
				if throw:
					frappe.throw("Denied doc Administrator", frappe.PermissionError)
				return False
			if doctype == "Has Role" and parent_doctype != "User":
				if throw:
					frappe.throw("Denied Has Role", frappe.PermissionError)
				return False
			return True

		# 1. Lookup with parent = doc.name (no explicit parenttype) denied BEFORE get_all runs
		with (
			patch("kta_system_utils.kta_zebra_utils.data_resolver.frappe.has_permission", side_effect=deny_admin_doc),
			patch("kta_system_utils.kta_zebra_utils.data_resolver.frappe.get_all") as mock_get_all,
		):
			# Allow reading test_user as primary doc, deny Administrator parent on lookup
			with self.assertRaises(frappe.PermissionError):
				resolve_context(
					{
						"primary_doctype": "User",
						"joins": [
							{
								"alias": "hr",
								"type": "lookup",
								"target_doctype": "Has Role",
								"filters": [{"field": "parent", "operator": "=", "value_source": "literal", "value": "Administrator"}],
							}
						],
					},
					docname=test_user,
					ignore_permissions=False,
				)
			# Without parenttype filter, fails closed without querying Has Role
			self.assertFalse(any(c.args and c.args[0] == "Has Role" for c in mock_get_all.call_args_list))

		# 2. Lookup with explicit parenttype="User" and parent="Administrator" denied before get_all
		with (
			patch("kta_system_utils.kta_zebra_utils.data_resolver.frappe.has_permission", side_effect=deny_admin_doc),
			patch("kta_system_utils.kta_zebra_utils.data_resolver.frappe.get_all") as mock_get_all,
		):
			with self.assertRaises(frappe.PermissionError):
				resolve_context(
					{
						"primary_doctype": "User",
						"joins": [
							{
								"alias": "hr",
								"type": "lookup",
								"target_doctype": "Has Role",
								"filters": [
									{"field": "parenttype", "operator": "=", "value_source": "literal", "value": "User"},
									{"field": "parent", "operator": "=", "value_source": "literal", "value": "Administrator"},
								],
							}
						],
					},
					docname=test_user,
					ignore_permissions=False,
				)
			self.assertFalse(any(c.args and c.args[0] == "Has Role" for c in mock_get_all.call_args_list))

		# 3. Lookup without parent filter that returns a row owned by Administrator fails closed post-fetch
		def fake_get_all_admin_row(doctype, **kwargs):
			if doctype == "Has Role":
				return [{"name": admin_role_row.name, "parent": "Administrator", "parenttype": "User", "role": admin_role_row.role}]
			return []

		with (
			patch("kta_system_utils.kta_zebra_utils.data_resolver.frappe.has_permission", side_effect=deny_admin_doc),
			patch("kta_system_utils.kta_zebra_utils.data_resolver.frappe.get_all", side_effect=fake_get_all_admin_row),
		):
			with self.assertRaises(frappe.PermissionError):
				resolve_context(
					{
						"primary_doctype": "User",
						"joins": [
							{
								"alias": "hr",
								"type": "lookup",
								"target_doctype": "Has Role",
								"filters": [
									{"field": "parenttype", "operator": "=", "value_source": "literal", "value": "User"},
									{"field": "role", "operator": "=", "value_source": "literal", "value": admin_role_row.role},
								],
							}
						],
					},
					docname=test_user,
					ignore_permissions=False,
				)

		# 4. Lookup with non-'=' parenttype operator fails closed
		with patch("kta_system_utils.kta_zebra_utils.data_resolver.frappe.has_permission", side_effect=deny_admin_doc):
			with self.assertRaises(frappe.PermissionError):
				resolve_context(
					{
						"primary_doctype": "User",
						"joins": [
							{
								"alias": "hr",
								"type": "lookup",
								"target_doctype": "Has Role",
								"filters": [
									{"field": "parenttype", "operator": "!=", "value_source": "literal", "value": "Role"},
								],
							}
						],
					},
					docname=test_user,
					ignore_permissions=False,
				)

		# 5. Lookup with parent=doc.name and omitted parenttype constrains parenttype="User" and limit_page_length=1
		real_get_all = frappe.get_all
		captured_calls = []

		def spy_get_all(doctype, **kwargs):
			captured_calls.append((doctype, kwargs))
			return real_get_all(doctype, **kwargs)

		def allow_user_reads(doctype=None, ptype="read", doc=None, user=None, throw=False, **kwargs):
			return True

		with (
			patch("kta_system_utils.kta_zebra_utils.data_resolver.frappe.has_permission", side_effect=allow_user_reads),
			patch("frappe.model.meta.Meta.get_permlevel_access", return_value=[0, 1]),
			patch("kta_system_utils.kta_zebra_utils.data_resolver.frappe.get_all", side_effect=spy_get_all),
		):
			resolve_context(
				{
					"primary_doctype": "User",
					"joins": [
						{
							"alias": "hr",
							"type": "lookup",
							"target_doctype": "Has Role",
							"filters": [{"field": "parent", "operator": "=", "value_source": "field", "value": "doc.name"}],
							"limit": 5,
						}
					],
				},
				docname=test_user,
				ignore_permissions=False,
			)
		has_role_calls = [c for c in captured_calls if c[0] == "Has Role"]
		self.assertEqual(len(has_role_calls), 1)
		self.assertIn(["parenttype", "=", "User"], has_role_calls[0][1]["filters"])
		self.assertEqual(has_role_calls[0][1]["limit_page_length"], 1)

		# 6. Link join targeting istable DocType checks parent document permission
		real_get_doc = frappe.get_doc
		link_perm_checks = []

		class _FakePrimary:
			name = test_user
			doctype = "User"

			def as_dict(self):
				return {"name": test_user, "owner": test_user, "child_id": admin_role_row.name}

		def fake_get_doc_for_link(dt, name=None, *args, **kwargs):
			if dt == "User" and name == test_user:
				return _FakePrimary()
			return real_get_doc(dt, name, *args, **kwargs)

		def spy_deny_admin_doc(doctype=None, ptype="read", doc=None, user=None, throw=False, parent_doctype=None, **kwargs):
			link_perm_checks.append((doctype, doc.name if hasattr(doc, "name") else doc))
			return deny_admin_doc(doctype=doctype, ptype=ptype, doc=doc, user=user, throw=throw, parent_doctype=parent_doctype, **kwargs)

		with (
			patch("kta_system_utils.kta_zebra_utils.data_resolver.frappe.has_permission", side_effect=spy_deny_admin_doc),
			patch("kta_system_utils.kta_zebra_utils.data_resolver.frappe.get_doc", side_effect=fake_get_doc_for_link),
			patch("kta_system_utils.kta_zebra_utils.data_resolver._filter_doc_dict", side_effect=lambda d, *a, **kw: d),
		):
			with self.assertRaises(frappe.PermissionError):
				resolve_context(
					{
						"primary_doctype": "User",
						"joins": [
							{
								"alias": "hr_link",
								"type": "link",
								"source_alias": "doc",
								"source_field": "child_id",
								"target_doctype": "Has Role",
							}
						],
					},
					docname=test_user,
					ignore_permissions=False,
				)
		self.assertIn(("User", "Administrator"), link_perm_checks)

		# 7. permlevel filtering strips permlevel > 0 fields for non-Admin users (keeping standard metadata)
		real_get_list = frappe.get_list
		list_calls = []

		def spy_get_list(doctype, **kwargs):
			if doctype == "User":
				list_calls.append((doctype, kwargs))
				return [{"name": test_user, "owner": "Administrator"}]
			return real_get_list(doctype, **kwargs)

		with (
			patch("kta_system_utils.kta_zebra_utils.data_resolver.frappe.has_permission", side_effect=allow_user_reads),
			patch("kta_system_utils.kta_zebra_utils.data_resolver.frappe.get_list", side_effect=spy_get_list),
		):
			ctx = resolve_context(
				{
					"primary_doctype": "User",
					"joins": [
						{
							"alias": "u_lk",
							"type": "lookup",
							"target_doctype": "User",
							"filters": [{"field": "name", "operator": "=", "value_source": "literal", "value": test_user}],
						}
					],
				},
				docname=test_user,
				ignore_permissions=False,
			)
		# permlevel=1 fields (roles, reset_password_key, role_profile_name) must be absent
		self.assertNotIn("roles", ctx["doc"])
		self.assertNotIn("reset_password_key", ctx["doc"])
		self.assertNotIn("role_profile_name", ctx["doc"])
		for std_field in ("name", "owner", "creation", "modified", "idx"):
			self.assertIn(std_field, ctx["doc"])

		self.assertEqual(len(list_calls), 1)
		queried_fields = list_calls[0][1]["fields"]
		self.assertNotIn("*", queried_fields)
		self.assertNotIn("reset_password_key", queried_fields)
		self.assertNotIn("role_profile_name", queried_fields)
		self.assertTrue({"name", "owner", "creation", "modified", "idx"}.issubset(set(queried_fields)))

	def test_validation_newline_bool_limit_and_dunder_path_blocking(self):
		# Trailing newlines rejected by fullmatch / \Z
		with self.assertRaises(frappe.ValidationError):
			validate_data_sources(
				{
					"primary_doctype": "User",
					"joins": [{"alias": "bad\n", "type": "link", "source_alias": "doc", "source_field": "owner", "target_doctype": "User"}],
				}
			)
		with self.assertRaises(frappe.ValidationError):
			validate_data_sources(
				{
					"primary_doctype": "User",
					"joins": [{"alias": "j1", "type": "link", "source_alias": "doc", "source_field": "owner\n", "target_doctype": "User"}],
				}
			)
		with self.assertRaises(frappe.ValidationError):
			validate_data_sources(
				{
					"primary_doctype": "User",
					"joins": [{"alias": "j1", "type": "lookup", "target_doctype": "Role", "order_by": "idx asc\n"}],
				}
			)

		# Bool and out-of-range limit rejected; bool truncate length rejected
		for bad_limit in (True, False, 0, -1, MAX_LOOKUP_LIMIT + 1):
			with self.assertRaises(frappe.ValidationError):
				validate_data_sources(
					{
						"primary_doctype": "User",
						"joins": [{"alias": "j1", "type": "lookup", "target_doctype": "Role", "limit": bad_limit}],
					}
				)
		for bad_len in (True, False):
			with self.assertRaises(frappe.ValidationError):
				validate_data_sources(
					{
						"primary_doctype": "",
						"computed_fields": [{"alias": "c1", "type": "truncate", "source_field": "a", "length": bad_len}],
					}
				)

		# _get_by_path blocks __dunder__ segments while allowing single-underscore Frappe fields
		class Dummy:
			_user_tags = ",urgent"

		dummy = Dummy()
		self.assertIsNone(_get_by_path(dummy, "__class__"))
		self.assertIsNone(_get_by_path(dummy, "__dict__"))
		self.assertIsNone(_get_by_path({"__class__": "secret"}, "__class__"))
		self.assertEqual(_get_by_path(dummy, "_user_tags"), ",urgent")

		ctx = resolve_context(
			{
				"primary_doctype": "",
				"manual_variables": [{"name": "x", "sample": "hello"}],
				"computed_fields": [{"alias": "cls", "type": "template", "expression": "{x.__class__}"}],
			}
		)
		self.assertEqual(ctx["calc"]["cls"], "")

	def test_child_table_parent_table_field_permlevel_enforced(self):
		test_user = self._ensure_restricted_user()
		admin_role_row = frappe.get_doc("User", "Administrator").roles[0]

		def allow_user_reads(doctype=None, ptype="read", doc=None, user=None, throw=False, **kwargs):
			return True

		frappe.set_user(test_user)

		# 1. Direct lookup join on Has Role (User.roles is permlevel=1) must fail closed before get_all
		with (
			patch("kta_system_utils.kta_zebra_utils.data_resolver.frappe.has_permission", side_effect=allow_user_reads),
			patch("kta_system_utils.kta_zebra_utils.data_resolver.frappe.get_all") as mock_get_all,
		):
			with self.assertRaises(frappe.PermissionError):
				resolve_context(
					{
						"primary_doctype": "User",
						"joins": [
							{
								"alias": "hr",
								"type": "lookup",
								"target_doctype": "Has Role",
								"filters": [
									{"field": "parent", "operator": "=", "value_source": "field", "value": "doc.name"},
									{"field": "parenttype", "operator": "=", "value_source": "literal", "value": "User"},
								],
							}
						],
					},
					docname=test_user,
					ignore_permissions=False,
				)
			self.assertFalse(any(c.args and c.args[0] == "Has Role" for c in mock_get_all.call_args_list))

		# 2. Direct link join on Has Role (User.roles is permlevel=1) must also fail closed
		real_get_doc = frappe.get_doc

		class _FakePrimary:
			name = test_user
			doctype = "User"

			def as_dict(self):
				return {"name": test_user, "owner": test_user, "child_id": admin_role_row.name}

		def fake_get_doc_for_link(dt, name=None, *args, **kwargs):
			if dt == "User" and name == test_user:
				return _FakePrimary()
			return real_get_doc(dt, name, *args, **kwargs)

		with (
			patch("kta_system_utils.kta_zebra_utils.data_resolver.frappe.has_permission", side_effect=allow_user_reads),
			patch("kta_system_utils.kta_zebra_utils.data_resolver.frappe.get_doc", side_effect=fake_get_doc_for_link),
		):
			with self.assertRaises(frappe.PermissionError):
				resolve_context(
					{
						"primary_doctype": "User",
						"joins": [
							{
								"alias": "hr_link",
								"type": "link",
								"source_alias": "doc",
								"source_field": "child_id",
								"target_doctype": "Has Role",
							}
						],
					},
					docname=test_user,
					ignore_permissions=False,
				)
