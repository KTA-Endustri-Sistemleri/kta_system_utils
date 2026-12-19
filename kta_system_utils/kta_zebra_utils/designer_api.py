# Copyright (c) 2026, KTA Endustri Sistemleri San. ve Tic. Ltd. Sti. and Contributors
# See license.txt

"""System Manager-gated whitelisted APIs for the Visual ZPL Label Designer."""

from __future__ import annotations

import base64
import json

import frappe
from frappe import _
from frappe.utils import cint, flt

from kta_system_utils.kta_zebra_utils import data_resolver
from kta_system_utils.kta_zebra_utils.printer_manager import (
    MockZebraPrinter,
    ZebraPrinterManager,
)
from kta_system_utils.kta_zebra_utils.zpl_compiler import convert_image_bytes_to_gfa
from kta_system_utils.kta_zebra_utils.zpl_parser import parse_zpl_to_design

_MAX_IMAGE_BYTES = 2 * 1024 * 1024
_MAX_BASE64_CHARS = ((_MAX_IMAGE_BYTES + 2) // 3) * 4


def _require_system_manager() -> None:
    user = getattr(frappe.session, "user", None)
    if not user or "System Manager" not in frappe.get_roles(user):
        frappe.throw(_("System Manager role is required."), frappe.PermissionError)


def _parse_json_object(raw_value: object, label: str, default: dict | None = None) -> dict:
    if raw_value is None:
        return dict(default) if default is not None else {}
    if isinstance(raw_value, str):
        stripped = raw_value.strip()
        if not stripped:
            return dict(default) if default is not None else {}
        try:
            parsed = json.loads(stripped)
        except (TypeError, ValueError) as exc:
            frappe.throw(_("Invalid {0} JSON: {1}").format(label, exc), frappe.ValidationError)
    else:
        parsed = raw_value

    if not isinstance(parsed, dict):
        frappe.throw(_("{0} must be a JSON object.").format(label), frappe.ValidationError)
    return parsed


@frappe.whitelist()
def list_designer_resources() -> dict:
    """Return available Zebra templates and printers for designer toolbar dropdowns."""
    _require_system_manager()
    templates = frappe.get_list(
        "KTA Zebra Templates",
        fields=["name", "editor_mode", "primary_doctype"],
        order_by="modified desc",
    )
    printers = frappe.get_list(
        "KTA Zebra Printers",
        fields=["name", "ip", "port"],
        filters={"docstatus": ["!=", 2]},
        order_by="name asc",
    )
    return {"templates": templates, "printers": printers}


@frappe.whitelist()
def get_template_design(template_name: str) -> dict:
    """Fetch a KTA Zebra Templates document with parsed layout and data_sources."""
    _require_system_manager()
    name = str(template_name or "").strip()
    if not name:
        frappe.throw(_("Template name is required."), frappe.ValidationError)

    doc = frappe.get_doc("KTA Zebra Templates", name)
    doc.check_permission("read")
    layout = _parse_json_object(doc.layout_json, "layout", default={"elements": []})
    data_sources = _parse_json_object(doc.data_sources_json, "data_sources", default={})

    width_mm = flt(doc.label_width_mm)
    height_mm = flt(doc.label_height_mm)
    dpi = cint(doc.dpi or 203)
    if dpi not in (203, 300):
        dpi = 203
    darkness = doc.print_darkness
    speed = doc.print_speed
    imported_from_raw = False

    elements = layout.get("elements") if isinstance(layout.get("elements"), list) else []
    if not elements and (doc.zebra_template or "").strip():
        parsed = parse_zpl_to_design(doc.zebra_template, default_dpi=dpi)
        if parsed["layout"]["elements"]:
            layout = parsed["layout"]
            imported_from_raw = True
            if not data_sources.get("primary_doctype") and not data_sources.get("manual_variables"):
                data_sources = parsed["data_sources"]
            if width_mm <= 0 or (width_mm == 100 and parsed["label_width_mm"] != 100):
                width_mm = parsed["label_width_mm"]
            if height_mm <= 0 or (height_mm == 50 and parsed["label_height_mm"] != 50):
                height_mm = parsed["label_height_mm"]
            if not darkness and parsed["print_darkness"] is not None:
                darkness = parsed["print_darkness"]
            if not speed and parsed["print_speed"] is not None:
                speed = parsed["print_speed"]

    return {
        "name": doc.name,
        "doctype_name": doc.doctype_name,
        "editor_mode": doc.editor_mode or "Raw ZPL",
        "primary_doctype": doc.primary_doctype or "",
        "label_width_mm": width_mm,
        "label_height_mm": height_mm,
        "dpi": dpi,
        "print_darkness": darkness,
        "print_speed": speed,
        "zebra_template": doc.zebra_template or "",
        "layout": layout,
        "data_sources": data_sources,
        "imported_from_raw": imported_from_raw,
        "modified": str(doc.modified or ""),
    }


def _resolve_unique_visual_copy_name(base_name: str, max_len: int = 140) -> str:
    base = str(base_name or "").strip()
    suffix = " (Görsel Kopya)"
    candidate = f"{base[: max(1, max_len - len(suffix))]}{suffix}"
    index = 2
    while frappe.db.exists("KTA Zebra Templates", candidate):
        numbered = f" (Görsel Kopya {index})"
        candidate = f"{base[: max(1, max_len - len(numbered))]}{numbered}"
        index += 1
    return candidate


@frappe.whitelist()
def create_visual_copy(source_template_name: str) -> dict:
    """Duplicate a template into Visual mode, importing raw ZPL when layout_json is empty."""
    _require_system_manager()
    source_name = str(source_template_name or "").strip()
    if not source_name:
        frappe.throw(_("Source template name is required."), frappe.ValidationError)

    source_doc = frappe.get_doc("KTA Zebra Templates", source_name)
    source_doc.check_permission("read")

    copy_name = _resolve_unique_visual_copy_name(source_doc.name)
    layout = _parse_json_object(source_doc.layout_json, "layout", default={"elements": []})
    data_sources = _parse_json_object(source_doc.data_sources_json, "data_sources", default={})

    width_mm = flt(source_doc.label_width_mm) if flt(source_doc.label_width_mm) > 0 else 100.0
    height_mm = flt(source_doc.label_height_mm) if flt(source_doc.label_height_mm) > 0 else 50.0
    dpi = cint(source_doc.dpi or 203)
    if dpi not in (203, 300):
        dpi = 203
    darkness = source_doc.print_darkness or None
    speed = source_doc.print_speed or None

    elements = layout.get("elements") if isinstance(layout.get("elements"), list) else []
    if not elements and (source_doc.zebra_template or "").strip():
        parsed = parse_zpl_to_design(source_doc.zebra_template, default_dpi=dpi)
        if parsed["layout"]["elements"]:
            layout = parsed["layout"]
            if not data_sources.get("primary_doctype") and not data_sources.get("manual_variables"):
                data_sources = parsed["data_sources"]
            width_mm = parsed["label_width_mm"]
            height_mm = parsed["label_height_mm"]
            if not darkness and parsed["print_darkness"] is not None:
                darkness = parsed["print_darkness"]
            if not speed and parsed["print_speed"] is not None:
                speed = parsed["print_speed"]

    copy_doc = frappe.get_doc(
        {
            "doctype": "KTA Zebra Templates",
            "doctype_name": copy_name,
            "editor_mode": "Visual",
            "primary_doctype": source_doc.primary_doctype or "",
            "label_width_mm": width_mm,
            "label_height_mm": height_mm,
            "dpi": str(dpi),
            "print_darkness": darkness,
            "print_speed": speed,
            "zebra_template": source_doc.zebra_template or "",
            "layout_json": json.dumps(layout, ensure_ascii=False),
            "data_sources_json": json.dumps(data_sources, ensure_ascii=False),
        }
    )
    copy_doc.insert()
    return {"name": copy_doc.name}


@frappe.whitelist()
def save_template_design(template_name: str, payload: str | dict) -> dict:
    """Create or update a Visual KTA Zebra Templates record and compile ZPL."""
    _require_system_manager()
    name = str(template_name or "").strip()
    if not name:
        frappe.throw(_("Template name is required."), frappe.ValidationError)

    data = _parse_json_object(payload, "payload")
    raw_layout = data["layout"] if "layout" in data else data.get("layout_json")
    layout = _parse_json_object(raw_layout, "layout", default={"elements": []})

    raw_ds = data["data_sources"] if "data_sources" in data else data.get("data_sources_json")
    ds_input = _parse_json_object(raw_ds, "data_sources", default={})

    top_primary = str(data.get("primary_doctype") or "").strip()
    ds_primary = str(ds_input.get("primary_doctype") or "").strip()
    if top_primary and ds_primary and top_primary != ds_primary:
        frappe.throw(
            _("Conflicting primary_doctype between payload ('{0}') and data_sources ('{1}').").format(
                top_primary, ds_primary
            ),
            frappe.ValidationError,
        )

    reconciled_primary = top_primary or ds_primary
    if reconciled_primary and not frappe.db.exists("DocType", reconciled_primary):
        frappe.throw(
            _("Invalid primary_doctype: '{0}'.").format(reconciled_primary),
            frappe.ValidationError,
        )

    ds_input = dict(ds_input)
    ds_input["primary_doctype"] = reconciled_primary
    validated_ds = data_resolver.validate_data_sources(ds_input)
    primary_doctype = validated_ds.get("primary_doctype", "")

    if frappe.db.exists("KTA Zebra Templates", name):
        doc = frappe.get_doc("KTA Zebra Templates", name)
    else:
        doc = frappe.new_doc("KTA Zebra Templates")
        doc.doctype_name = name

    doc.editor_mode = "Visual"
    doc.primary_doctype = primary_doctype or None
    doc.layout_json = json.dumps(layout)
    doc.data_sources_json = json.dumps(validated_ds)

    if "label_width_mm" in data and data["label_width_mm"] not in (None, ""):
        doc.label_width_mm = flt(data["label_width_mm"])
    elif not doc.label_width_mm:
        doc.label_width_mm = 100

    if "label_height_mm" in data and data["label_height_mm"] not in (None, ""):
        doc.label_height_mm = flt(data["label_height_mm"])
    elif not doc.label_height_mm:
        doc.label_height_mm = 50

    if "dpi" in data and data["dpi"] not in (None, ""):
        doc.dpi = str(cint(data["dpi"]))
    elif not doc.dpi:
        doc.dpi = "203"

    if "print_darkness" in data:
        raw_darkness = data["print_darkness"]
        doc.print_darkness = None if raw_darkness in (None, "") else cint(raw_darkness)

    if "print_speed" in data:
        raw_speed = data["print_speed"]
        doc.print_speed = None if raw_speed in (None, "") else cint(raw_speed)

    if doc.is_new():
        doc.insert()
    else:
        doc.save()

    return {
        "name": doc.name,
        "zebra_template": doc.zebra_template or "",
        "modified": str(doc.modified or ""),
    }


@frappe.whitelist()
def get_doctype_schema(doctype: str) -> dict:
    """Return read-permission-checked field metadata for a DocType."""
    _require_system_manager()
    return data_resolver.get_doctype_schema(doctype)


@frappe.whitelist()
def preview_template_data(
    data_sources_json: str | dict,
    docname: str | None = None,
    row_index: int = 0,
) -> dict:
    """Resolve template data sources for live preview with fail-closed permissions."""
    _require_system_manager()
    ds_dict = _parse_json_object(data_sources_json, "data_sources_json", default={})
    ds = data_resolver.validate_data_sources(ds_dict)

    try:
        requested_idx = int(0 if row_index in (None, "") else row_index)
    except (TypeError, ValueError) as exc:
        frappe.throw(_("Invalid row_index: {0}").format(exc), frappe.ValidationError)

    if ds.get("child_table", {}).get("enabled"):
        rows = data_resolver.resolve_context(
            ds,
            docname=docname,
            row_index=None,
            ignore_permissions=False,
        )
        if isinstance(rows, list):
            row_count = len(rows)
            clamped_idx = max(0, min(requested_idx, max(0, row_count - 1)))
            ctx = rows[clamped_idx] if rows else {}
            return {"context": ctx, "row_count": row_count, "row_index": clamped_idx}
        return {"context": rows, "row_count": 1, "row_index": 0}

    ctx = data_resolver.resolve_context(
        ds,
        docname=docname,
        row_index=0,
        ignore_permissions=False,
    )
    return {"context": ctx, "row_count": 1, "row_index": 0}


@frappe.whitelist()
def convert_image_to_gfa(
    image_base64: str,
    width_mm: float,
    height_mm: float,
    dpi: int = 203,
    threshold: int = 128,
    dither: int = 0,
) -> dict:
    """Decode base64/data-URI image (<= 2 MB) and convert to ZPL ^GFA RLE payload."""
    _require_system_manager()
    if not isinstance(image_base64, str) or not image_base64.strip():
        frappe.throw(_("Image base64 payload is required."), frappe.ValidationError)

    b64_str = image_base64.strip()
    if b64_str.startswith("data:"):
        header, sep, payload_part = b64_str.partition(",")
        if not sep or ";base64" not in header.lower():
            frappe.throw(_("Invalid base64 image data URI."), frappe.ValidationError)
        b64_str = payload_part

    b64_compact = "".join(b64_str.split())
    if not b64_compact:
        frappe.throw(_("Image base64 payload is empty."), frappe.ValidationError)
    if len(b64_compact) > _MAX_BASE64_CHARS:
        frappe.throw(_("Image exceeds maximum allowed size of 2 MB."), frappe.ValidationError)

    try:
        raw_bytes = base64.b64decode(b64_compact, validate=True)
    except (ValueError, TypeError) as exc:
        frappe.throw(_("Invalid base64 image data: {0}").format(exc), frappe.ValidationError)

    if len(raw_bytes) > _MAX_IMAGE_BYTES:
        frappe.throw(
            _("Image size {0} exceeds limit of {1} bytes.").format(len(raw_bytes), _MAX_IMAGE_BYTES),
            frappe.ValidationError,
        )

    try:
        return convert_image_bytes_to_gfa(
            raw_bytes,
            width_mm=flt(width_mm),
            height_mm=flt(height_mm),
            dpi=203 if dpi in (None, "") else cint(dpi),
            threshold=cint(128 if threshold in (None, "") else threshold),
            dither=bool(cint(dither)),
            max_bytes=_MAX_IMAGE_BYTES,
        )
    except (ValueError, TypeError) as exc:
        frappe.throw(str(exc), frappe.ValidationError)


@frappe.whitelist()
def test_print_zpl(printer_name: str, zpl_content: str) -> dict:
    """Send raw ZPL to a permitted KTA Zebra Printers device for test printing."""
    _require_system_manager()
    printer_name = str(printer_name or "").strip()
    if not printer_name:
        frappe.throw(_("Printer name is required."), frappe.ValidationError)
    if not isinstance(zpl_content, str) or not zpl_content.strip():
        frappe.throw(_("ZPL content is required."), frappe.ValidationError)

    if not frappe.db.exists("KTA Zebra Printers", printer_name):
        frappe.throw(
            _("Printer '{0}' does not exist.").format(printer_name),
            frappe.DoesNotExistError,
        )

    if not ZebraPrinterManager._user_can_print(frappe.session.user, printer_name):
        frappe.throw(
            _("You do not have permission to print to '{0}'.").format(printer_name),
            frappe.PermissionError,
        )

    if frappe.conf.get("use_mock_zebra_printer") or getattr(frappe.flags, "in_test", False):
        printer = MockZebraPrinter()
    else:
        printer = ZebraPrinterManager().get_printer_instance(printer_name)
        if not printer:
            frappe.throw(
                _("Printer '{0}' could not be initialized.").format(printer_name),
                frappe.DoesNotExistError,
            )

    err = printer.send(zpl_content)
    if isinstance(err, dict) and err.get("status") == "error":
        return {
            "status": "error",
            "printer": printer_name,
            "message": err.get("message") or _("Failed to send ZPL to printer."),
        }
    if err:
        return {
            "status": "error",
            "printer": printer_name,
            "message": str(err),
        }

    return {"status": "ok", "printer": printer_name}
