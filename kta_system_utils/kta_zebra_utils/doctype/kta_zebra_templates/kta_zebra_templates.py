# Copyright (c) 2025, Framras AS and contributors
# For license information, please see license.txt

import json

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint, flt

from kta_system_utils.kta_zebra_utils.zpl_compiler import compile_layout_to_zpl

_VALID_EDITOR_MODES = ("Raw ZPL", "Visual")
_VALID_DPIS = ("203", "300")


class KTAZebraTemplates(Document):
	def validate(self):
		if not self.editor_mode:
			self.editor_mode = "Raw ZPL"
		if self.editor_mode not in _VALID_EDITOR_MODES:
			frappe.throw(_("Invalid Editor Mode: {0}").format(self.editor_mode))

		width_mm = flt(self.label_width_mm)
		height_mm = flt(self.label_height_mm)
		dpi_str = str(self.dpi or "")

		if self.editor_mode == "Visual":
			if width_mm <= 0:
				frappe.throw(_("Label Width (mm) must be greater than 0."))
			if height_mm <= 0:
				frappe.throw(_("Label Height (mm) must be greater than 0."))
			if dpi_str not in _VALID_DPIS:
				frappe.throw(_("DPI must be 203 or 300."))
		else:
			if width_mm < 0:
				frappe.throw(_("Label Width (mm) must be greater than 0."))
			if height_mm < 0:
				frappe.throw(_("Label Height (mm) must be greater than 0."))
			if dpi_str and dpi_str not in _VALID_DPIS:
				frappe.throw(_("DPI must be 203 or 300."))

		darkness = None
		if self.print_darkness not in (None, ""):
			darkness_val = cint(self.print_darkness)
			if darkness_val < 0 or darkness_val > 30:
				frappe.throw(_("Print Darkness must be between 0 and 30."))
			# Frappe Int columns store 0 in MariaDB when left blank; omit ^MD unless > 0.
			if darkness_val > 0:
				darkness = darkness_val

		speed = None
		if self.print_speed not in (None, "", 0):
			speed_val = cint(self.print_speed)
			if speed_val < 2 or speed_val > 12:
				frappe.throw(_("Print Speed must be between 2 and 12."))
			speed = speed_val

		if self.editor_mode == "Visual" and self.layout_json:
			try:
				layout = json.loads(self.layout_json)
			except (TypeError, ValueError) as exc:
				frappe.throw(_("Invalid Layout JSON: {0}").format(exc))
			if not isinstance(layout, dict):
				frappe.throw(_("Layout JSON must be a JSON object."))

			try:
				self.zebra_template = compile_layout_to_zpl(
					layout,
					width_mm=width_mm,
					height_mm=height_mm,
					dpi=cint(dpi_str),
					darkness=darkness,
					speed=speed,
				)
			except ValueError as exc:
				frappe.throw(_("Failed to compile visual layout to ZPL: {0}").format(exc))

	def on_update(self):
		self._clear_template_cache()

	def on_trash(self):
		self._clear_template_cache()

	def _clear_template_cache(self):
		cache = frappe.cache()
		cache.delete_value(f"kta_zebra_template_{self.name}")
		cache.delete_value(f"kta_zebra_template_meta_{self.name}")
