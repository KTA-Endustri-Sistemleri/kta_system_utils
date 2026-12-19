# Copyright (c) 2026, KTA Endustri Sistemleri San. ve Tic. Ltd. Sti. and Contributors
# See license.txt

import re
from datetime import date

_BLOCK_RE = re.compile(r"\^XA(.*?)\^XZ", re.DOTALL | re.IGNORECASE)
_HAS_FIELDS_RE = re.compile(r"\^(?:FO|FT|GB|FD)", re.IGNORECASE)
_BY_RE = re.compile(r"\^BY(\d+)?(?:,([^,^]*))?(?:,(\d+))?", re.IGNORECASE)
_ORIGIN_RE = re.compile(r"\^(FO|FT)(\d+),(\d+)", re.IGNORECASE)
_GB_RE = re.compile(
	r"\^GB(\d+)(?:,(\d*))?(?:,(\d*))?(?:,([BW]))?(?:,(\d+))?", re.IGNORECASE
)
_BC_RE = re.compile(r"\^BC([NRIB])?(?:,(\d*))?(?:,([YN]))?", re.IGNORECASE)
_BE_RE = re.compile(r"\^BE([NRIB])?(?:,(\d*))?(?:,([YN]))?", re.IGNORECASE)
_B3_RE = re.compile(
	r"\^B3([NRIB])?(?:,[YN]?)?(?:,(\d*))?(?:,([YN]))?", re.IGNORECASE
)
_BQ_RE = re.compile(r"\^BQ([NRIB])?(?:,(\d*))?(?:,(\d+))?", re.IGNORECASE)
_BX_RE = re.compile(r"\^BX([NRIB])?(?:,(\d+))?", re.IGNORECASE)
_GFA_RE = re.compile(r"\^GFA?,(\d+),(\d+),(\d+),([0-9A-Fa-fG-Zg-z,:!\s]+)")
_FONT_RE = re.compile(r"\^A([A-Z0-9])([NRIB])?(?:,(\d*))?(?:,(\d*))?", re.IGNORECASE)
_FB_RE = re.compile(r"\^FB(\d+)(?:,(\d*))?(?:,(\d*))?(?:,([LCRJ]))?", re.IGNORECASE)
_FD_RE = re.compile(r"\^FD(.*)$", re.DOTALL)
_FH_RE = re.compile(r"\^FH([\\_\x21-\x7e])?", re.IGNORECASE)
_DATA_TOKEN_RE = re.compile(r"\{data\.([A-Za-z_][A-Za-z0-9_]*)\}")
_QR_PREFIX_RE = re.compile(r"^[LMQH][AM],")
_CODE128_PREFIX_RE = re.compile(r"^>[:;9]")
_ALLOWED_FONTS = {"0", "D", "E"}
_ALLOWED_ROTS = {"N", "R", "I", "B"}


def _clamp(value: float, low: float, high: float) -> float:
	return max(low, min(high, value))


def _default_sample(var_name: str) -> str:
	lower = var_name.lower()
	if lower in ("qty", "quantity", "miktar", "count", "adet"):
		return "100"
	if "date" in lower or "tarih" in lower:
		return date.today().strftime("%d.%m.%Y")
	if "barcode" in lower or "sut" in lower:
		return "26000010001"
	if "uom" in lower or "birim" in lower:
		return "ADET"
	return var_name.upper()


def _decode_fh_escapes(text: str, fh_char: str) -> str:
	"""Decode ZPL ^FH hex escapes (e.g. \\5E -> ^, \\& -> newline) outside {data.*} tokens."""
	parts = _DATA_TOKEN_RE.split(text)
	rebuilt: list[str] = []
	esc_re = re.compile(re.escape(fh_char) + r"([0-9A-Fa-f]{2}|&)")

	def _replace_esc(match: re.Match[str]) -> str:
		code = match.group(1)
		if code == "&":
			return "\n"
		try:
			return bytes.fromhex(code).decode("latin1")
		except ValueError:
			return match.group(0)

	for idx, seg in enumerate(parts):
		if idx % 2 == 1:
			rebuilt.append(f"{{data.{seg}}}")
		else:
			decoded = seg.replace(r"\&", "\n")
			decoded = esc_re.sub(_replace_esc, decoded)
			rebuilt.append(decoded)
	return "".join(rebuilt)


def _extract_fd_text(chunk: str, is_barcode: bool = False) -> str:
	fd_match = _FD_RE.search(chunk)
	if not fd_match:
		return ""
	raw = fd_match.group(1)
	fh_match = _FH_RE.search(chunk[: fd_match.start()])
	if is_barcode:
		raw = _CODE128_PREFIX_RE.sub("", raw)
	if fh_match:
		fh_char = fh_match.group(1) or "_"
		raw = _decode_fh_escapes(raw, fh_char)
	return raw


def _adjust_ft_origin(
	origin_type: str, x: int, y: int, rot: str, height_dots: int
) -> tuple[int, int]:
	if origin_type != "FT":
		return x, y
	if rot == "N":
		return x, max(0, y - height_dots)
	if rot == "B":
		return max(0, x - height_dots), y
	return x, y


def _extract_printer_settings(zpl: str) -> tuple[int | None, int | None]:
	darkness: int | None = None
	speed: int | None = None

	for m in re.finditer(r"(?:~SD|\^MD)(\d+)", zpl, re.IGNORECASE):
		val = int(m.group(1))
		if 0 <= val <= 30:
			darkness = val

	for m in re.finditer(r"\^PR(\d+)", zpl, re.IGNORECASE):
		val = int(m.group(1))
		if 2 <= val <= 12:
			speed = val

	return darkness, speed


def _pick_label_block(zpl: str) -> str:
	blocks = [b for b in _BLOCK_RE.findall(zpl) if _HAS_FIELDS_RE.search(b)]
	if blocks:
		return blocks[-1]
	return zpl if _HAS_FIELDS_RE.search(zpl) else ""


def parse_zpl_to_design(zpl: str, default_dpi: int = 203) -> dict:
	"""Parse raw ZPL (including ZebraDesigner output) into visual editor layout JSON."""
	dpi_int = int(default_dpi) if str(default_dpi) in ("203", "300") else 203
	dpmm = dpi_int / 25.4

	empty_result = {
		"label_width_mm": 100.0,
		"label_height_mm": 50.0,
		"dpi": str(dpi_int),
		"print_darkness": None,
		"print_speed": None,
		"layout": {"elements": []},
		"data_sources": {
			"primary_doctype": "",
			"joins": [],
			"child_table": {
				"enabled": False,
				"source_alias": "doc",
				"fieldname": "",
				"alias": "row",
			},
			"computed_fields": [],
			"manual_variables": [],
		},
		"warnings": [],
	}

	if not zpl or not isinstance(zpl, str):
		return empty_result

	darkness, speed = _extract_printer_settings(zpl)
	empty_result["print_darkness"] = darkness
	empty_result["print_speed"] = speed

	block = _pick_label_block(zpl)
	if not block:
		return empty_result

	pw_match = re.search(r"\^PW(\d+)", block, re.IGNORECASE)
	ll_match = re.search(r"\^LL(\d+)", block, re.IGNORECASE)

	current_by_mw = 2
	current_by_height = round(10 * dpmm)
	elements: list[dict] = []
	warnings: list[str] = []
	max_x_dots = 0
	max_y_dots = 0
	max_geom_x_dots = 0
	seen_vars: list[str] = []
	seen_var_set: set[str] = set()

	def _record_vars(text: str) -> None:
		for vm in _DATA_TOKEN_RE.finditer(text):
			var_name = vm.group(1)
			if var_name not in seen_var_set:
				seen_var_set.add(var_name)
				seen_vars.append(var_name)

	chunks = re.split(r"\^FS", block, flags=re.IGNORECASE)
	for idx, raw_chunk in enumerate(chunks, start=1):
		chunk = raw_chunk.strip()
		if not chunk:
			continue

		# Track stateful ^BY settings even if they appear before ^FO/^FT in this chunk
		for by_match in _BY_RE.finditer(chunk):
			if by_match.group(1):
				current_by_mw = int(_clamp(int(by_match.group(1)), 1, 5))
			if by_match.group(3):
				current_by_height = max(8, int(by_match.group(3)))

		origin_match = _ORIGIN_RE.search(chunk)
		if not origin_match:
			continue

		origin_type = origin_match.group(1).upper()
		raw_x = int(origin_match.group(2))
		raw_y = int(origin_match.group(3))
		reverse = "^FR" in chunk.upper()
		el_id = f"zpl_{idx}"

		# 1. Graphic box / line (^GB)
		gb_match = _GB_RE.search(chunk)
		if gb_match and "^FD" not in chunk.upper():
			w_val = int(gb_match.group(1))
			h_val = int(gb_match.group(2)) if gb_match.group(2) else 0
			t_val = int(gb_match.group(3)) if gb_match.group(3) else 1
			color = (gb_match.group(4) or "B").upper()
			rounding = int(_clamp(int(gb_match.group(5) or 0), 0, 8))
			t_eff = max(1, t_val)

			is_line = w_val == 0 or h_val == 0 or w_val <= t_eff or h_val <= t_eff
			w_dots = max(w_val, t_eff)
			h_dots = max(h_val, t_eff)
			max_x_dots = max(max_x_dots, raw_x + w_dots)
			max_geom_x_dots = max(max_geom_x_dots, raw_x + w_dots)
			max_y_dots = max(max_y_dots, raw_y + h_dots)

			elements.append(
				{
					"id": el_id,
					"type": "line" if is_line else "box",
					"x": round(raw_x / dpmm, 2),
					"y": round(raw_y / dpmm, 2),
					"w": round(w_dots / dpmm, 2),
					"h": round(h_dots / dpmm, 2),
					"rotation": "N",
					"thickness_mm": round(t_eff / dpmm, 2),
					"color": color if color in ("B", "W") else "B",
					"filled": False if is_line else (t_eff >= min(w_dots, h_dots)),
					"rounding": 0 if is_line else rounding,
					"reverse": reverse,
				}
			)
			continue

		# 2. Image (^GFA)
		gfa_match = _GFA_RE.search(chunk)
		if gfa_match:
			total_bytes = int(gfa_match.group(2))
			bytes_per_row = max(1, int(gfa_match.group(3)))
			gfa_data = gfa_match.group(4).strip()
			rows = max(1, total_bytes // bytes_per_row)
			w_dots = bytes_per_row * 8
			max_x_dots = max(max_x_dots, raw_x + w_dots)
			max_y_dots = max(max_y_dots, raw_y + rows)
			elements.append(
				{
					"id": el_id,
					"type": "image",
					"x": round(raw_x / dpmm, 2),
					"y": round(raw_y / dpmm, 2),
					"w": round(w_dots / dpmm, 1),
					"h": round(rows / dpmm, 1),
					"rotation": "N",
					"gfa_data": gfa_data,
					"total_bytes": total_bytes,
					"bytes_per_row": bytes_per_row,
					"threshold": 128,
					"dither": False,
					"preview_png_base64": "",
				}
			)
			continue

		# 3. 1D Barcodes (^BC / ^BE / ^B3)
		bc_match = _BC_RE.search(chunk)
		be_match = _BE_RE.search(chunk) if not bc_match else None
		b3_match = _B3_RE.search(chunk) if not (bc_match or be_match) else None
		b1d_match = bc_match or be_match or b3_match
		if b1d_match:
			symbology = "code128" if bc_match else ("ean13" if be_match else "code39")
			rot = (b1d_match.group(1) or "N").upper()
			rot = rot if rot in _ALLOWED_ROTS else "N"
			h_param = b1d_match.group(2)
			bh_dots = max(8, int(h_param)) if h_param else current_by_height
			show_flag = (b1d_match.group(3) or "Y").upper()
			content = _extract_fd_text(chunk, is_barcode=(symbology == "code128"))
			_record_vars(content)

			x_dots, y_dots = _adjust_ft_origin(origin_type, raw_x, raw_y, rot, bh_dots)
			w_est_dots = min(450, max(120, len(content) * current_by_mw * 11))
			w_mm = max(20.0, round(w_est_dots / dpmm, 1))
			h_mm = round(bh_dots / dpmm, 1)
			max_x_dots = max(max_x_dots, x_dots + (bh_dots if rot in ("R", "B") else w_est_dots))
			max_y_dots = max(max_y_dots, y_dots + (w_est_dots if rot in ("R", "B") else bh_dots))

			elements.append(
				{
					"id": el_id,
					"type": "barcode_1d",
					"x": round(x_dots / dpmm, 2),
					"y": round(y_dots / dpmm, 2),
					"w": w_mm,
					"h": h_mm,
					"rotation": rot,
					"symbology": symbology,
					"content": content,
					"module_width": current_by_mw,
					"show_text": show_flag != "N",
				}
			)
			continue

		# 4. 2D Barcodes (^BQ / ^BX)
		bq_match = _BQ_RE.search(chunk)
		bx_match = _BX_RE.search(chunk) if not bq_match else None
		if bq_match or bx_match:
			if bq_match:
				rot = (bq_match.group(1) or "N").upper()
				mag = int(_clamp(int(bq_match.group(3) or 4), 2, 10))
				raw_fd = _extract_fd_text(chunk, is_barcode=False)
				ec = "M"
				if _QR_PREFIX_RE.match(raw_fd):
					ec = raw_fd[0].upper()
					raw_fd = raw_fd[3:]
				symbology = "qr"
				content = raw_fd
			else:
				rot = (bx_match.group(1) or "N").upper()
				mag = int(_clamp(int(bx_match.group(2) or 4), 2, 10))
				ec = "M"
				symbology = "datamatrix"
				content = _extract_fd_text(chunk, is_barcode=False)

			rot = rot if rot in _ALLOWED_ROTS else "N"
			_record_vars(content)
			size_mm = round(max(12.0, mag * 3.5), 1)
			size_dots = round(size_mm * dpmm)
			max_x_dots = max(max_x_dots, raw_x + size_dots)
			max_y_dots = max(max_y_dots, raw_y + size_dots)

			elements.append(
				{
					"id": el_id,
					"type": "barcode_2d",
					"x": round(raw_x / dpmm, 2),
					"y": round(raw_y / dpmm, 2),
					"w": size_mm,
					"h": size_mm,
					"rotation": rot,
					"symbology": symbology,
					"content": content,
					"magnification": mag,
					"error_correction": ec,
				}
			)
			continue

		# 5. Text (^A... + ^FD...)
		font_match = _FONT_RE.search(chunk)
		if font_match and "^FD" in chunk.upper():
			raw_font = font_match.group(1).upper()
			font = raw_font if raw_font in _ALLOWED_FONTS else "0"
			rot = (font_match.group(2) or "N").upper()
			rot = rot if rot in _ALLOWED_ROTS else "N"
			fh_dots = max(8, int(font_match.group(3))) if font_match.group(3) else 24
			fw_dots = int(font_match.group(4)) if font_match.group(4) else None

			fb_match = _FB_RE.search(chunk)
			fb_width = int(fb_match.group(1)) if fb_match else None
			max_lines = max(1, int(fb_match.group(2))) if (fb_match and fb_match.group(2)) else 1
			align = (fb_match.group(4) or "L").upper() if fb_match else "L"
			if align == "J":
				align = "L"

			content = _extract_fd_text(chunk, is_barcode=False)
			_record_vars(content)

			x_dots, y_dots = _adjust_ft_origin(origin_type, raw_x, raw_y, rot, fh_dots)
			if fb_width:
				w_dots = max(fh_dots, fb_width)
			else:
				est_text = _DATA_TOKEN_RE.sub("XXXXXXXXXXXX", content)
				w_dots = max(
					fh_dots * 2,
					round(len(est_text) * (fw_dots or fh_dots) * 0.78 + fh_dots * 0.5),
				)
			h_dots = max(fh_dots, round(fh_dots * max_lines * 1.2))
			max_geom_x_dots = max(max_geom_x_dots, x_dots + (h_dots if rot in ("R", "B") else 0))
			max_x_dots = max(max_x_dots, x_dots + (h_dots if rot in ("R", "B") else w_dots))
			max_y_dots = max(max_y_dots, y_dots + (w_dots if rot in ("R", "B") else h_dots))

			elements.append(
				{
					"id": el_id,
					"type": "text",
					"x": round(x_dots / dpmm, 2),
					"y": round(y_dots / dpmm, 2),
					"w": round(w_dots / dpmm, 2),
					"h": round(h_dots / dpmm, 2),
					"rotation": rot,
					"content": content,
					"font": font,
					"font_height_mm": round(fh_dots / dpmm, 2),
					"font_width_mm": round(fw_dots / dpmm, 2) if fw_dots else None,
					"align": align if align in ("L", "C", "R") else "L",
					"max_lines": max_lines,
					"reverse": reverse,
					"_auto_w": not bool(fb_width),
				}
			)
			continue

	# Infer label height and width
	if ll_match:
		label_height_mm = round(int(ll_match.group(1)) / dpmm, 1)
	elif max_y_dots > 0:
		label_height_mm = round(max_y_dots / dpmm + 2.0, 1)
	else:
		label_height_mm = 50.0

	if pw_match:
		label_width_mm = round(int(pw_match.group(1)) / dpmm, 1)
	elif dpi_int == 203 and 600 <= max_geom_x_dots <= 805:
		label_width_mm = 100.0
	elif max_geom_x_dots > 0:
		label_width_mm = round((max_geom_x_dots + 16) / dpmm, 1)
	elif max_x_dots > 0:
		label_width_mm = round((max_x_dots + 16) / dpmm, 1)
	else:
		label_width_mm = 100.0

	label_width_mm = round(_clamp(label_width_mm, 10.0, 300.0), 1)
	label_height_mm = round(_clamp(label_height_mm, 10.0, 400.0), 1)

	# Clamp auto-estimated horizontal text boxes to label right edge and strip internal flag
	for el in elements:
		is_auto_w = el.pop("_auto_w", False)
		if is_auto_w and el.get("type") == "text" and el.get("rotation") in ("N", "I"):
			max_w = max(2.0, round(label_width_mm - el["x"] - 1.0, 2))
			if el["w"] > max_w:
				el["w"] = max_w

	manual_variables = [
		{
			"name": var_name,
			"label": var_name.replace("_", " ").title(),
			"sample": _default_sample(var_name),
		}
		for var_name in seen_vars
	]

	empty_result.update(
		{
			"label_width_mm": label_width_mm,
			"label_height_mm": label_height_mm,
			"layout": {"elements": elements},
			"data_sources": {
				"primary_doctype": "",
				"joins": [],
				"child_table": {
					"enabled": False,
					"source_alias": "doc",
					"fieldname": "",
					"alias": "row",
				},
				"computed_fields": [],
				"manual_variables": manual_variables,
			},
			"warnings": warnings,
		}
	)
	return empty_result
