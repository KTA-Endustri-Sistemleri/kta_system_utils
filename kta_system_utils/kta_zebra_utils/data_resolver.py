# Copyright (c) 2026, KTA Endustri Sistemleri San. ve Tic. Ltd. Sti. and Contributors
# See license.txt

"""Declarative ORM multi-table data resolver and single-pass ZPL renderer."""

from __future__ import annotations

import re

import frappe
from frappe import _

from kta_system_utils.kta_zebra_utils.zpl_compiler import (
    escape_zpl_text_value,
    sanitize_barcode_value,
)

MAX_JOINS = 15
MAX_LOOKUP_LIMIT = 100
ALLOWED_OPERATORS = {"=", "!=", "like", "in"}
RESERVED_ALIASES = {"doc", "row", "sys", "calc"}

_FIELDNAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*\Z")
_ORDER_BY_CLAUSE_RE = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*)(?:\s+(asc|desc))?\Z", re.IGNORECASE)
_TEMPLATE_TOKEN_RE = re.compile(r"\{([A-Za-z_][A-Za-z0-9_.]*)\}")
_RENDER_TOKEN_RE = re.compile(r"\{\{|\}\}|\{data\.([A-Za-z_][A-Za-z0-9_.]*)\}")
_BARCODE_CMD_RE = re.compile(r"\^(?:BC|BE|B3|BQ|BX)(?=[A-Z0-9,])")

_EXCLUDED_FIELDTYPES = frozenset({"Section Break", "Column Break", "Tab Break", "HTML", "Button"})
_STD_QUERY_FIELDS = ("name", "owner", "creation", "modified", "idx")
_STD_CHILD_QUERY_FIELDS = (*_STD_QUERY_FIELDS, "parent", "parenttype", "parentfield")
_STD_DOC_FIELDS = frozenset((*_STD_CHILD_QUERY_FIELDS, "modified_by", "docstatus", "doctype"))
_STANDARD_FIELDS = (
    {"fieldname": "name", "label": "ID", "fieldtype": "Data", "options": None},
    {"fieldname": "creation", "label": "Created On", "fieldtype": "Datetime", "options": None},
    {"fieldname": "modified", "label": "Last Modified", "fieldtype": "Datetime", "options": None},
    {"fieldname": "owner", "label": "Created By", "fieldtype": "Link", "options": "User"},
)
_VALID_COMPUTED_TYPES = frozenset(
    {"template", "format_qty", "format_date", "uppercase", "lowercase", "truncate"}
)


def _assert_fieldname(value: object, label: str) -> str:
    if not isinstance(value, str) or not _FIELDNAME_RE.fullmatch(value):
        frappe.throw(
            _("Invalid {0}: {1}").format(label, repr(value)),
            frappe.ValidationError,
        )
    return value


def _validate_order_by(order_by: object) -> str:
    if order_by in (None, ""):
        return ""
    if not isinstance(order_by, str):
        frappe.throw(_("order_by must be a string."), frappe.ValidationError)
    if "\n" in order_by or "\r" in order_by:
        frappe.throw(_("Invalid order_by clause: {0}").format(repr(order_by)), frappe.ValidationError)
    clauses: list[str] = []
    for raw_clause in order_by.split(","):
        clause = raw_clause.strip()
        if not clause:
            continue
        match = _ORDER_BY_CLAUSE_RE.fullmatch(clause)
        if not match:
            frappe.throw(
                _("Invalid order_by clause: {0}").format(clause),
                frappe.ValidationError,
            )
        field = match.group(1)
        direction = (match.group(2) or "asc").lower()
        clauses.append(f"{field} {direction}")
    return ", ".join(clauses)


def _validate_field_path(path: object, label: str) -> str:
    if not isinstance(path, str) or not path:
        frappe.throw(
            _("Invalid {0}: {1}").format(label, repr(path)),
            frappe.ValidationError,
        )
    parts = path.split(".")
    for part in parts:
        _assert_fieldname(part, label)
    return path


def _validate_joins(raw_joins: object) -> list[dict]:
    if raw_joins in (None, []):
        return []
    if not isinstance(raw_joins, list):
        frappe.throw(_("joins must be a list."), frappe.ValidationError)
    if len(raw_joins) > MAX_JOINS:
        frappe.throw(
            _("Maximum {0} joins allowed (got {1}).").format(MAX_JOINS, len(raw_joins)),
            frappe.ValidationError,
        )

    normalized: list[dict] = []
    join_aliases: set[str] = set()
    deps: dict[str, set[str]] = {}

    for idx, entry in enumerate(raw_joins):
        if not isinstance(entry, dict):
            frappe.throw(
                _("Join at index {0} must be an object.").format(idx),
                frappe.ValidationError,
            )
        alias = _assert_fieldname(entry.get("alias"), "join alias")
        if alias in RESERVED_ALIASES:
            frappe.throw(
                _("Join alias '{0}' is reserved.").format(alias),
                frappe.ValidationError,
            )
        if alias in join_aliases:
            frappe.throw(
                _("Duplicate join alias: '{0}'.").format(alias),
                frappe.ValidationError,
            )

        join_type = str(entry.get("type") or "").strip().lower()
        target_doctype = str(entry.get("target_doctype") or "").strip()
        if not target_doctype:
            frappe.throw(
                _("Join '{0}' requires target_doctype.").format(alias),
                frappe.ValidationError,
            )

        alias_deps: set[str] = set()
        if join_type == "link":
            source_alias = _assert_fieldname(entry.get("source_alias"), "source_alias")
            source_field = _assert_fieldname(entry.get("source_field"), "source_field")
            if source_alias != "doc":
                alias_deps.add(source_alias)
            normalized.append(
                {
                    "alias": alias,
                    "type": "link",
                    "source_alias": source_alias,
                    "source_field": source_field,
                    "target_doctype": target_doctype,
                }
            )
        elif join_type == "lookup":
            raw_filters = entry.get("filters") or []
            if not isinstance(raw_filters, list):
                frappe.throw(
                    _("Join '{0}' filters must be a list.").format(alias),
                    frappe.ValidationError,
                )
            norm_filters: list[dict] = []
            for f_entry in raw_filters:
                if not isinstance(f_entry, dict):
                    frappe.throw(
                        _("Filter in join '{0}' must be an object.").format(alias),
                        frappe.ValidationError,
                    )
                field = _assert_fieldname(f_entry.get("field"), "filter field")
                operator = str(f_entry.get("operator") or "").strip().lower()
                if operator not in ALLOWED_OPERATORS:
                    frappe.throw(
                        _("Disallowed filter operator '{0}' in join '{1}'.").format(operator, alias),
                        frappe.ValidationError,
                    )
                value_source = str(f_entry.get("value_source") or "literal").strip().lower()
                if value_source not in ("literal", "field"):
                    frappe.throw(
                        _("Invalid value_source '{0}' in join '{1}'.").format(value_source, alias),
                        frappe.ValidationError,
                    )
                val = f_entry.get("value")
                if value_source == "field":
                    val = _validate_field_path(val, "filter value field")
                    parts = val.split(".")
                    if len(parts) < 2:
                        frappe.throw(
                            _("Filter field reference '{0}' must be in 'alias.field' format.").format(val),
                            frappe.ValidationError,
                        )
                    ref_alias = parts[0]
                    if ref_alias != "doc":
                        alias_deps.add(ref_alias)
                norm_filters.append(
                    {
                        "field": field,
                        "operator": operator,
                        "value_source": value_source,
                        "value": val,
                    }
                )

            order_by = _validate_order_by(entry.get("order_by"))
            raw_limit = entry.get("limit", 1)
            if isinstance(raw_limit, bool):
                frappe.throw(
                    _("Invalid limit in join '{0}': {1}").format(alias, repr(raw_limit)),
                    frappe.ValidationError,
                )
            try:
                limit = int(raw_limit)
            except (TypeError, ValueError):
                frappe.throw(
                    _("Invalid limit in join '{0}': {1}").format(alias, repr(raw_limit)),
                    frappe.ValidationError,
                )
            if limit < 1 or limit > MAX_LOOKUP_LIMIT:
                frappe.throw(
                    _("Join '{0}' limit must be between 1 and {1}.").format(alias, MAX_LOOKUP_LIMIT),
                    frappe.ValidationError,
                )

            normalized.append(
                {
                    "alias": alias,
                    "type": "lookup",
                    "target_doctype": target_doctype,
                    "filters": norm_filters,
                    "order_by": order_by,
                    "limit": limit,
                }
            )
        else:
            frappe.throw(
                _("Unsupported join type '{0}' for alias '{1}'.").format(join_type, alias),
                frappe.ValidationError,
            )

        join_aliases.add(alias)
        deps[alias] = alias_deps

    # Unknown alias check
    for alias, alias_deps in deps.items():
        for dep in alias_deps:
            if dep not in join_aliases:
                frappe.throw(
                    _("Join '{0}' references unknown alias '{1}'.").format(alias, dep),
                    frappe.ValidationError,
                )

    # Cycle detection (3-color DFS)
    visit_state: dict[str, int] = {}

    def _dfs(node: str) -> None:
        state = visit_state.get(node, 0)
        if state == 1:
            frappe.throw(
                _("Circular join dependency detected involving alias '{0}'.").format(node),
                frappe.ValidationError,
            )
        if state == 2:
            return
        visit_state[node] = 1
        for dep in deps[node]:
            _dfs(dep)
        visit_state[node] = 2

    for alias in deps:
        _dfs(alias)

    # Declaration-order check (source_alias must be declared before use)
    defined_so_far: set[str] = {"doc"}
    for join in normalized:
        alias = join["alias"]
        for dep in deps[alias]:
            if dep not in defined_so_far:
                frappe.throw(
                    _("Join '{0}' references alias '{1}' before it is defined.").format(alias, dep),
                    frappe.ValidationError,
                )
        defined_so_far.add(alias)

    return normalized


def _validate_child_table(raw_ct: object, known_aliases: set[str]) -> dict:
    if not raw_ct:
        return {"enabled": False}
    if not isinstance(raw_ct, dict):
        frappe.throw(_("child_table must be an object."), frappe.ValidationError)
    if not raw_ct.get("enabled"):
        return {"enabled": False}

    source_alias = _assert_fieldname(raw_ct.get("source_alias") or "doc", "child_table source_alias")
    if source_alias not in known_aliases:
        frappe.throw(
            _("child_table references unknown source_alias '{0}'.").format(source_alias),
            frappe.ValidationError,
        )
    fieldname = _assert_fieldname(raw_ct.get("fieldname"), "child_table fieldname")
    alias = _assert_fieldname(raw_ct.get("alias") or "row", "child_table alias")
    if alias in (RESERVED_ALIASES - {"row"}) or alias in (known_aliases - {"doc"}):
        frappe.throw(
            _("Invalid child_table alias '{0}'.").format(alias),
            frappe.ValidationError,
        )
    return {
        "enabled": True,
        "source_alias": source_alias,
        "fieldname": fieldname,
        "alias": alias,
    }


def _validate_computed_fields(raw_computed: object) -> list[dict]:
    if raw_computed in (None, []):
        return []
    if not isinstance(raw_computed, list):
        frappe.throw(_("computed_fields must be a list."), frappe.ValidationError)

    normalized: list[dict] = []
    seen_aliases: set[str] = set()
    for idx, entry in enumerate(raw_computed):
        if not isinstance(entry, dict):
            frappe.throw(
                _("computed_fields entry at index {0} must be an object.").format(idx),
                frappe.ValidationError,
            )
        alias = _assert_fieldname(entry.get("alias"), "computed field alias")
        if alias in seen_aliases:
            frappe.throw(
                _("Duplicate computed field alias: '{0}'.").format(alias),
                frappe.ValidationError,
            )
        cf_type = str(entry.get("type") or "").strip().lower()
        if cf_type not in _VALID_COMPUTED_TYPES:
            frappe.throw(
                _("Unsupported computed field type '{0}' for alias '{1}'.").format(cf_type, alias),
                frappe.ValidationError,
            )

        item: dict = {"alias": alias, "type": cf_type}
        if cf_type == "template":
            expr = entry.get("expression")
            if not isinstance(expr, str):
                frappe.throw(
                    _("Computed template field '{0}' requires string expression.").format(alias),
                    frappe.ValidationError,
                )
            item["expression"] = expr
        else:
            item["source_field"] = _validate_field_path(
                entry.get("source_field"), f"computed field '{alias}' source_field"
            )
            if cf_type == "truncate":
                raw_len = entry.get("length")
                if raw_len is None:
                    raw_len = entry.get("max_length", 30)
                if isinstance(raw_len, bool):
                    frappe.throw(
                        _("Invalid truncate length for computed field '{0}'.").format(alias),
                        frappe.ValidationError,
                    )
                try:
                    length = int(raw_len)
                except (TypeError, ValueError):
                    frappe.throw(
                        _("Invalid truncate length for computed field '{0}'.").format(alias),
                        frappe.ValidationError,
                    )
                item["length"] = length
        seen_aliases.add(alias)
        normalized.append(item)
    return normalized


def _validate_manual_variables(raw_vars: object) -> list[dict]:
    if raw_vars in (None, []):
        return []
    if not isinstance(raw_vars, list):
        frappe.throw(_("manual_variables must be a list."), frappe.ValidationError)

    normalized: list[dict] = []
    seen_names: set[str] = set()
    for idx, entry in enumerate(raw_vars):
        if not isinstance(entry, dict):
            frappe.throw(
                _("manual_variables entry at index {0} must be an object.").format(idx),
                frappe.ValidationError,
            )
        name = _assert_fieldname(entry.get("name"), "manual variable name")
        if name in seen_names:
            frappe.throw(
                _("Duplicate manual variable name: '{0}'.").format(name),
                frappe.ValidationError,
            )
        sample = entry.get("sample")
        normalized.append(
            {
                "name": name,
                "label": str(entry.get("label") or name),
                "sample": "" if sample is None else sample,
            }
        )
        seen_names.add(name)
    return normalized


def validate_data_sources(data_sources: dict) -> dict:
    """Validate and normalize a declarative data_sources configuration dict."""
    if data_sources is None:
        return {
            "primary_doctype": "",
            "joins": [],
            "child_table": {"enabled": False},
            "computed_fields": [],
            "manual_variables": [],
        }
    if not isinstance(data_sources, dict):
        frappe.throw(_("data_sources must be a JSON object."), frappe.ValidationError)

    primary_doctype = str(data_sources.get("primary_doctype") or "").strip()
    joins = _validate_joins(data_sources.get("joins"))
    known_aliases = {"doc"} | {j["alias"] for j in joins}
    child_table = _validate_child_table(data_sources.get("child_table"), known_aliases)
    computed_fields = _validate_computed_fields(data_sources.get("computed_fields"))
    manual_variables = _validate_manual_variables(data_sources.get("manual_variables"))

    return {
        "primary_doctype": primary_doctype,
        "joins": joins,
        "child_table": child_table,
        "computed_fields": computed_fields,
        "manual_variables": manual_variables,
    }


def get_doctype_schema(doctype: str) -> dict:
    """Return read-permission-checked field metadata for a DocType."""
    doctype = str(doctype or "").strip()
    if not doctype:
        frappe.throw(_("DocType is required."), frappe.ValidationError)

    if not frappe.has_permission(doctype, "read", throw=True):
        frappe.throw(_("No read permission for {0}.").format(doctype), frappe.PermissionError)

    meta = frappe.get_meta(doctype)
    fields: list[dict] = [dict(sf) for sf in _STANDARD_FIELDS]
    seen_fieldnames = {sf["fieldname"] for sf in _STANDARD_FIELDS}
    link_fields: list[dict] = []
    table_fields: list[dict] = []

    for df in meta.fields:
        if not df.fieldname or df.fieldtype in _EXCLUDED_FIELDTYPES:
            continue
        entry = {
            "fieldname": df.fieldname,
            "label": df.label or df.fieldname,
            "fieldtype": df.fieldtype,
            "options": df.options,
        }
        if df.fieldname not in seen_fieldnames:
            fields.append(entry)
            seen_fieldnames.add(df.fieldname)
        if df.fieldtype == "Link" and df.options:
            link_fields.append(dict(entry))
        elif df.fieldtype == "Table" and df.options:
            table_fields.append(dict(entry))

    return {
        "doctype": doctype,
        "fields": fields,
        "link_fields": link_fields,
        "table_fields": table_fields,
    }


def _get_by_path(obj: object, path: str):
    cur = obj
    for part in path.split("."):
        if part.startswith("__") and part.endswith("__"):
            return None
        if cur is None:
            return None
        if isinstance(cur, dict):
            cur = cur.get(part)
        else:
            try:
                cur = getattr(cur, part)
            except AttributeError:
                get_fn = getattr(cur, "get", None)
                cur = get_fn(part) if callable(get_fn) else None
    return cur


def _build_sys_context() -> dict:
    now_dt = frappe.utils.now_datetime()
    current_user = getattr(frappe.session, "user", None) or "Guest"
    fullname = frappe.utils.get_fullname(current_user) or current_user
    return {
        "print_date": now_dt.strftime("%d.%m.%Y"),
        "print_date_iso": now_dt.strftime("%Y-%m-%d"),
        "print_time": now_dt.strftime("%H:%M"),
        "current_user": current_user,
        "current_user_fullname": fullname,
    }


def _compute_fields(computed_fields: list[dict], context: dict) -> dict:
    if not computed_fields:
        return {}
    from kta_system_utils.kta_zebra_utils.printer_manager import ZebraPrinterManager

    results: dict = {}
    for cf in computed_fields:
        alias = cf["alias"]
        cf_type = cf["type"]
        if cf_type == "template":
            expr = cf["expression"]
            results[alias] = _TEMPLATE_TOKEN_RE.sub(
                lambda m: "" if (v := _get_by_path(context, m.group(1))) is None else str(v),
                expr,
            )
            continue

        val = _get_by_path(context, cf["source_field"])
        if cf_type == "format_qty":
            if val in (None, ""):
                results[alias] = ""
            else:
                try:
                    results[alias] = ZebraPrinterManager.format_qty(float(val))
                except (TypeError, ValueError):
                    results[alias] = str(val)
        elif cf_type == "format_date":
            if val in (None, ""):
                results[alias] = ""
            else:
                try:
                    results[alias] = frappe.utils.getdate(val).strftime("%d.%m.%Y")
                except (TypeError, ValueError):
                    results[alias] = str(val)
        elif cf_type == "uppercase":
            results[alias] = "" if val is None else str(val).upper()
        elif cf_type == "lowercase":
            results[alias] = "" if val is None else str(val).lower()
        elif cf_type == "truncate":
            length = cf.get("length", 30)
            if val is None or length <= 0:
                results[alias] = ""
            else:
                results[alias] = str(val)[:length]
    return results


def _should_filter_permlevels(ignore_permissions: bool) -> bool:
    return (not ignore_permissions) and (getattr(frappe.session, "user", None) != "Administrator")


def _get_permitted_query_fields(
    doctype: str,
    parent_doctype: str | None = None,
    ignore_permissions: bool = False,
) -> list[str]:
    if not _should_filter_permlevels(ignore_permissions):
        return ["*"]
    meta = frappe.get_meta(doctype)
    is_child = bool(meta.istable)
    permitted = set(
        meta.get_permitted_fieldnames(
            parenttype=parent_doctype if is_child else None,
            permission_type="read",
            with_virtual_fields=False,
        )
    )
    std_fields = _STD_CHILD_QUERY_FIELDS if is_child else _STD_QUERY_FIELDS
    return sorted(permitted | set(std_fields))


def _filter_doc_dict(
    doc_dict: dict,
    doctype: str,
    parent_doctype: str | None = None,
    ignore_permissions: bool = False,
) -> dict:
    if not _should_filter_permlevels(ignore_permissions):
        return doc_dict
    meta = frappe.get_meta(doctype)
    is_child = bool(meta.istable)
    effective_parent = parent_doctype if is_child else None
    allowed_levels = set(meta.get_permlevel_access("read", parenttype=effective_parent))
    permitted = set(
        meta.get_permitted_fieldnames(
            parenttype=effective_parent,
            permission_type="read",
            with_virtual_fields=True,
        )
    )
    table_fields = {df.fieldname: df for df in meta.get_table_fields()}

    filtered: dict = {}
    for key, val in doc_dict.items():
        if key in _STD_DOC_FIELDS or key in permitted:
            filtered[key] = val
        elif key in table_fields:
            df = table_fields[key]
            if df.permlevel in allowed_levels:
                child_dt = df.options
                if isinstance(val, (list, tuple)) and child_dt:
                    filtered[key] = [
                        _filter_doc_dict(r, child_dt, parent_doctype=doctype, ignore_permissions=False)
                        if isinstance(r, dict)
                        else r
                        for r in val
                    ]
                else:
                    filtered[key] = val
    return filtered


def _assert_doc_read_permission(doctype: str, docname_or_doc: object, label: str | None = None) -> None:
    if not frappe.has_permission(doctype, "read", doc=docname_or_doc, throw=True):
        frappe.throw(
            _("No read permission for {0}.").format(label or doctype),
            frappe.PermissionError,
        )


def _resolve_child_parent_doctype(
    target_doctype: str,
    filters: list[dict] | None,
    alias_doctypes: dict[str, str],
    base_ctx: dict | None = None,
) -> tuple[str | None, bool]:
    """Return (parent_doctype, has_explicit_parenttype_eq) for an istable lookup."""
    explicit_values: set[str] = set()
    if filters:
        for flt in filters:
            if flt["field"] != "parenttype":
                continue
            if flt["operator"] != "=":
                frappe.throw(
                    _("Child table lookup '{0}' requires '=' operator on parenttype.").format(target_doctype),
                    frappe.PermissionError,
                )
            if flt["value_source"] == "literal":
                raw_val = flt.get("value")
            else:
                raw_val = _get_by_path(base_ctx or {}, str(flt.get("value") or ""))
            if not isinstance(raw_val, str) or not raw_val.strip():
                frappe.throw(
                    _("Unable to verify parent DocType for child table '{0}'.").format(target_doctype),
                    frappe.PermissionError,
                )
            explicit_values.add(raw_val.strip())

        if len(explicit_values) > 1:
            frappe.throw(
                _("Conflicting parenttype filters for child table '{0}'.").format(target_doctype),
                frappe.PermissionError,
            )
        if len(explicit_values) == 1:
            return next(iter(explicit_values)), True

        for flt in filters:
            if flt["field"] == "parent" and flt["operator"] == "=" and flt["value_source"] == "field":
                ref_alias = str(flt.get("value") or "").split(".", 1)[0]
                if ref_alias in alias_doctypes:
                    return alias_doctypes[ref_alias], False
    return None, False


def _extract_parentfield_filters(
    filters: list[dict] | None,
    base_ctx: dict | None = None,
) -> list[str]:
    values: list[str] = []
    if not filters:
        return values
    for flt in filters:
        if flt["field"] != "parentfield" or flt["operator"] != "=":
            continue
        raw_val = (
            flt.get("value")
            if flt["value_source"] == "literal"
            else _get_by_path(base_ctx or {}, str(flt.get("value") or ""))
        )
        if isinstance(raw_val, str) and raw_val.strip():
            values.append(raw_val.strip())
    return values


def _assert_parent_table_field_permission(
    parent_doctype: str,
    target_doctype: str,
    parentfield: str | None = None,
    ignore_permissions: bool = False,
) -> None:
    """Verify a Table field exists on parent_doctype for target_doctype and user has read permlevel."""
    if not _should_filter_permlevels(ignore_permissions):
        return
    parent_meta = frappe.get_meta(parent_doctype)
    table_fields = [df for df in parent_meta.get_table_fields() if df.options == target_doctype]
    if parentfield:
        table_fields = [df for df in table_fields if df.fieldname == parentfield]
    if not table_fields:
        frappe.throw(
            _("No accessible Table field for {0} on {1}.").format(target_doctype, parent_doctype),
            frappe.PermissionError,
        )
    allowed_levels = set(parent_meta.get_permlevel_access("read"))
    if not any(df.permlevel in allowed_levels for df in table_fields):
        frappe.throw(
            _("No read permission for Table field {0} on {1}.").format(
                parentfield or target_doctype, parent_doctype
            ),
            frappe.PermissionError,
        )


def _check_target_doctype_permission(
    target_doctype: str,
    filters: list[dict] | None = None,
    alias_doctypes: dict[str, str] | None = None,
    base_ctx: dict | None = None,
) -> tuple[bool, str | None, bool]:
    """Enforce fail-closed read permission on a link/lookup target DocType.

    Returns (is_child_table, parent_doctype, has_explicit_parenttype).
    """
    meta = frappe.get_meta(target_doctype)
    is_child = bool(meta.istable)
    parent_doctype: str | None = None
    has_explicit_pt = False

    if is_child:
        parent_doctype, has_explicit_pt = _resolve_child_parent_doctype(
            target_doctype, filters, alias_doctypes or {}, base_ctx=base_ctx
        )
        if parent_doctype:
            allowed = frappe.has_permission(
                target_doctype, "read", throw=True, parent_doctype=parent_doctype
            )
            parentfields = _extract_parentfield_filters(filters, base_ctx=base_ctx)
            if parentfields:
                for pf in parentfields:
                    _assert_parent_table_field_permission(parent_doctype, target_doctype, parentfield=pf)
            else:
                _assert_parent_table_field_permission(parent_doctype, target_doctype)
        else:
            if getattr(frappe.session, "user", None) != "Administrator":
                frappe.throw(
                    _("No read permission for child DocType {0} without parent DocType.").format(target_doctype),
                    frappe.PermissionError,
                )
            allowed = frappe.has_permission(target_doctype, "read", throw=True)
    else:
        allowed = frappe.has_permission(target_doctype, "read", throw=True)

    if not allowed:
        frappe.throw(_("No read permission for {0}.").format(target_doctype), frappe.PermissionError)
    return is_child, parent_doctype, has_explicit_pt


def _to_plain_dict(obj: object) -> dict:
    if isinstance(obj, dict):
        return dict(obj)
    as_dict = getattr(obj, "as_dict", None)
    if callable(as_dict):
        return as_dict()
    return {}


def _resolve_lookup_join(
    join: dict,
    base_ctx: dict,
    ignore_permissions: bool,
    is_child_table: bool,
    parent_doctype: str | None = None,
    has_explicit_parenttype: bool = False,
) -> dict:
    target_doctype = join["target_doctype"]
    orm_filters: list[list] = []
    parent_eq_values: list[str] = []

    for flt in join.get("filters", []):
        field = flt["field"]
        op = flt["operator"]
        if flt["value_source"] == "field":
            val = _get_by_path(base_ctx, flt["value"])
            if val in (None, "") and op in ("=", "like", "in"):
                return {}
        else:
            val = flt.get("value")

        if op == "in":
            if isinstance(val, str):
                val = [p.strip() for p in val.split(",") if p.strip()]
            elif isinstance(val, tuple):
                val = list(val)
            if not val:
                return {}

        if field == "parent" and op == "=" and isinstance(val, str) and val:
            parent_eq_values.append(val)
        orm_filters.append([field, op, val])

    if is_child_table and not ignore_permissions:
        if parent_doctype and not has_explicit_parenttype:
            orm_filters.append(["parenttype", "=", parent_doctype])
        if parent_doctype:
            for parent_val in parent_eq_values:
                try:
                    _assert_doc_read_permission(
                        parent_doctype,
                        parent_val,
                        label=f"{parent_doctype} {parent_val}",
                    )
                except frappe.DoesNotExistError:
                    return {}

    query_fields = _get_permitted_query_fields(
        target_doctype,
        parent_doctype=parent_doctype,
        ignore_permissions=ignore_permissions,
    )
    query_kwargs = {
        "filters": orm_filters,
        "fields": query_fields,
        "order_by": join.get("order_by") or None,
        "limit_page_length": 1,
    }
    if ignore_permissions or is_child_table:
        rows = frappe.get_all(target_doctype, **query_kwargs)
    else:
        rows = frappe.get_list(target_doctype, **query_kwargs)

    if not rows:
        return {}

    row = dict(rows[0])
    if is_child_table and not ignore_permissions:
        row_pt = row.get("parenttype") or parent_doctype
        row_parent = row.get("parent")
        if not row_pt or not row_parent:
            frappe.throw(
                _("Unable to verify parent read permission for child DocType {0}.").format(target_doctype),
                frappe.PermissionError,
            )
        _assert_doc_read_permission(row_pt, row_parent, label=f"{row_pt} {row_parent}")
        _assert_parent_table_field_permission(
            row_pt,
            target_doctype,
            parentfield=row.get("parentfield"),
            ignore_permissions=ignore_permissions,
        )
    return row


def resolve_context(
    data_sources: dict,
    docname: str | None = None,
    row_index: int | None = None,
    extra_data: dict | None = None,
    ignore_permissions: bool = False,
) -> dict | list[dict]:
    """Resolve declarative multi-table data sources into a template context dict or list."""
    ds = validate_data_sources(data_sources)
    sys_ctx = _build_sys_context()

    primary_doctype = ds["primary_doctype"]
    if not primary_doctype:
        ctx: dict = {}
        for var in ds["manual_variables"]:
            ctx[var["name"]] = var["sample"]
        if isinstance(extra_data, dict):
            ctx.update(extra_data)
        ctx["sys"] = sys_ctx
        ctx["calc"] = _compute_fields(ds["computed_fields"], ctx)
        return ctx

    if not docname:
        frappe.throw(
            _("docname is required when primary_doctype is set."),
            frappe.ValidationError,
        )

    if not ignore_permissions:
        if not frappe.has_permission(primary_doctype, "read", throw=True):
            frappe.throw(
                _("No read permission for {0}.").format(primary_doctype),
                frappe.PermissionError,
            )

    primary_doc = frappe.get_doc(primary_doctype, docname)
    if not ignore_permissions:
        _assert_doc_read_permission(
            primary_doctype, primary_doc, label=f"{primary_doctype} {docname}"
        )

    base_ctx: dict = {
        "doc": _filter_doc_dict(
            primary_doc.as_dict(),
            primary_doctype,
            ignore_permissions=ignore_permissions,
        ),
        "sys": sys_ctx,
    }
    alias_doctypes: dict[str, str] = {"doc": primary_doctype}

    for join in ds["joins"]:
        alias = join["alias"]
        target_doctype = join["target_doctype"]
        is_child_table = bool(frappe.get_meta(target_doctype).istable)
        parent_doctype: str | None = None
        has_explicit_pt = False

        if join["type"] == "link":
            if not ignore_permissions and not is_child_table:
                _check_target_doctype_permission(
                    target_doctype,
                    filters=join.get("filters"),
                    alias_doctypes=alias_doctypes,
                    base_ctx=base_ctx,
                )

            source_obj = base_ctx.get(join["source_alias"])
            link_val = source_obj.get(join["source_field"]) if isinstance(source_obj, dict) else None
            if not link_val:
                if not ignore_permissions and is_child_table:
                    _check_target_doctype_permission(
                        target_doctype,
                        filters=join.get("filters"),
                        alias_doctypes=alias_doctypes,
                        base_ctx=base_ctx,
                    )
                base_ctx[alias] = {}
            else:
                try:
                    linked_doc = frappe.get_doc(target_doctype, link_val)
                except frappe.DoesNotExistError:
                    if not ignore_permissions and is_child_table:
                        _check_target_doctype_permission(
                            target_doctype,
                            filters=join.get("filters"),
                            alias_doctypes=alias_doctypes,
                            base_ctx=base_ctx,
                        )
                    base_ctx[alias] = {}
                else:
                    link_parent_dt: str | None = None
                    if not ignore_permissions:
                        if is_child_table:
                            link_parent_dt = getattr(linked_doc, "parenttype", None)
                            link_parent_name = getattr(linked_doc, "parent", None)
                            if not link_parent_dt or not link_parent_name:
                                frappe.throw(
                                    _("Unable to verify parent read permission for child DocType {0}.").format(
                                        target_doctype
                                    ),
                                    frappe.PermissionError,
                                )
                            if not frappe.has_permission(link_parent_dt, "read", throw=True):
                                frappe.throw(
                                    _("No read permission for {0}.").format(link_parent_dt),
                                    frappe.PermissionError,
                                )
                            _assert_doc_read_permission(
                                link_parent_dt,
                                link_parent_name,
                                label=f"{link_parent_dt} {link_parent_name}",
                            )
                            _assert_parent_table_field_permission(
                                link_parent_dt,
                                target_doctype,
                                parentfield=getattr(linked_doc, "parentfield", None),
                                ignore_permissions=ignore_permissions,
                            )
                        else:
                            _assert_doc_read_permission(
                                target_doctype,
                                linked_doc,
                                label=f"{target_doctype} {link_val}",
                            )
                    base_ctx[alias] = _filter_doc_dict(
                        linked_doc.as_dict(),
                        target_doctype,
                        parent_doctype=link_parent_dt,
                        ignore_permissions=ignore_permissions,
                    )
        else:
            if not ignore_permissions:
                is_child_table, parent_doctype, has_explicit_pt = _check_target_doctype_permission(
                    target_doctype,
                    filters=join.get("filters"),
                    alias_doctypes=alias_doctypes,
                    base_ctx=base_ctx,
                )
            base_ctx[alias] = _resolve_lookup_join(
                join,
                base_ctx,
                ignore_permissions=ignore_permissions,
                is_child_table=is_child_table,
                parent_doctype=parent_doctype,
                has_explicit_parenttype=has_explicit_pt,
            )
        alias_doctypes[alias] = target_doctype

    if isinstance(extra_data, dict):
        base_ctx.update(extra_data)

    ct = ds["child_table"]
    if ct.get("enabled"):
        src_obj = base_ctx.get(ct["source_alias"])
        raw_rows = src_obj.get(ct["fieldname"]) if isinstance(src_obj, dict) else []
        rows = list(raw_rows) if isinstance(raw_rows, (list, tuple)) else []
        row_alias = ct["alias"]

        if row_index is not None:
            row_dict = _to_plain_dict(rows[row_index]) if 0 <= row_index < len(rows) else {}
            single_ctx = dict(base_ctx)
            single_ctx[row_alias] = row_dict
            single_ctx["calc"] = _compute_fields(ds["computed_fields"], single_ctx)
            return single_ctx

        results: list[dict] = []
        for row in rows:
            item_ctx = dict(base_ctx)
            item_ctx[row_alias] = _to_plain_dict(row)
            item_ctx["calc"] = _compute_fields(ds["computed_fields"], item_ctx)
            results.append(item_ctx)
        return results

    base_ctx["calc"] = _compute_fields(ds["computed_fields"], base_ctx)
    return base_ctx


def _detect_field_sanitizer(zpl_template: str, token_start: int):
    last_fs = zpl_template.rfind("^FS", 0, token_start)
    last_xa = zpl_template.rfind("^XA", 0, token_start)
    field_start = max(
        0,
        last_fs + 3 if last_fs != -1 else 0,
        last_xa + 3 if last_xa != -1 else 0,
    )
    fd_pos = zpl_template.rfind("^FD", field_start, token_start)
    if fd_pos == -1:
        return None
    prefix = zpl_template[field_start:fd_pos]
    if "^FH\\" in prefix:
        return escape_zpl_text_value
    if _BARCODE_CMD_RE.search(prefix):
        return sanitize_barcode_value
    return None


def render_zpl_with_context(
    zpl_template: str,
    context: dict,
    sanitize_dynamic: bool = True,
) -> str:
    """Substitute {data.<path>} tokens in a single pass with field-aware ZPL sanitization."""
    template = "" if zpl_template is None else str(zpl_template)

    def _replace(match: re.Match[str]) -> str:
        token = match.group(0)
        if token == "{{":
            return "{"
        if token == "}}":
            return "}"

        val = _get_by_path(context, match.group(1))
        text = "" if val is None else str(val)
        if sanitize_dynamic:
            sanitizer = _detect_field_sanitizer(template, match.start())
            if sanitizer is not None:
                text = sanitizer(text)
        return text

    return _RENDER_TOKEN_RE.sub(_replace, template)
