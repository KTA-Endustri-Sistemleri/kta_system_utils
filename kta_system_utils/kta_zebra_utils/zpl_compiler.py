# Copyright (c) 2026, KTA Endustri Sistemleri San. ve Tic. Ltd. Sti. and Contributors
# See license.txt

"""Deterministic ZPL compiler and Pillow ^GFA RLE image encoder."""

from __future__ import annotations

import base64
import io
import math
import re
from collections.abc import Callable

from PIL import Image

_DATA_TOKEN_RE = re.compile(r"\{data\.[A-Za-z_][A-Za-z0-9_.]*\}")
_BARCODE_STRIP_RE = re.compile(r"[\r\n^~]")

_VALID_ROTATIONS = {"N", "R", "I", "B"}
_VALID_ALIGNMENTS = {"L", "C", "R"}
_VALID_VALIGNS = {"T", "M", "B"}
_VALID_QR_EC = {"L", "M", "Q", "H"}
_VALID_COLORS = {"B", "W"}


def mm_to_dots(mm: float, dpi: int) -> int:
    """Convert millimeters to printer dots at the given DPI."""
    return round(float(mm) * float(dpi) / 25.4)


def escape_zpl_text_value(value: str) -> str:
    """Escape ZPL control characters for use inside ^FH\\^FD fields."""
    text = "" if value is None else str(value)
    text = text.replace("\\", "\\5C")
    text = text.replace("^", "\\5E")
    text = text.replace("~", "\\7E")
    text = text.replace("\r\n", "\\&").replace("\n", "\\&").replace("\r", "")
    return text


def sanitize_barcode_value(value: str) -> str:
    """Strip ZPL control and line-break characters from barcode payloads."""
    text = "" if value is None else str(value)
    return _BARCODE_STRIP_RE.sub("", text)


def _compile_content(content: str, static_fn: Callable[[str], str]) -> str:
    """Compile mixed static text and {data.*} bindings for ZPL output."""
    text = "" if content is None else str(content)
    parts: list[str] = []
    pos = 0
    for match in _DATA_TOKEN_RE.finditer(text):
        if match.start() > pos:
            static_seg = text[pos : match.start()]
            parts.append(static_fn(static_seg).replace("{", "{{").replace("}", "}}"))
        parts.append(match.group(0))
        pos = match.end()
    if pos < len(text):
        static_seg = text[pos:]
        parts.append(static_fn(static_seg).replace("{", "{{").replace("}", "}}"))
    return "".join(parts)


def _encode_rle_run(ch: str, count: int) -> str:
    """Encode a run of identical hex nibbles using ZPL repeat count tokens."""
    if count == 1:
        return ch
    out: list[str] = []
    while count > 0:
        chunk = min(count, 400)
        count -= chunk
        if chunk == 1:
            out.append(ch)
            continue
        twenties, rem = divmod(chunk, 20)
        prefix = ""
        if twenties:
            prefix += chr(ord("g") + twenties - 1)
        if rem:
            prefix += chr(ord("G") + rem - 1)
        out.append(f"{prefix}{ch}")
    return "".join(out)


def _encode_gfa_row(row: str) -> str:
    """Compress a single uppercase hex row for ^GFA."""
    if not row:
        return ""

    suffix = ""
    stripped = row.rstrip("0")
    if len(stripped) < len(row):
        row = stripped
        suffix = ","
    else:
        stripped = row.rstrip("F")
        if len(stripped) < len(row):
            row = stripped
            suffix = "!"

    if not row:
        return suffix

    encoded: list[str] = []
    cur = row[0]
    run_len = 1
    for ch in row[1:]:
        if ch == cur:
            run_len += 1
        else:
            encoded.append(_encode_rle_run(cur, run_len))
            cur = ch
            run_len = 1
    encoded.append(_encode_rle_run(cur, run_len))
    if suffix:
        encoded.append(suffix)
    return "".join(encoded)


def encode_gfa_rle(hex_rows: list[str]) -> str:
    """Compress hex bitmap rows using ZPL ^GFA ASCII RLE encoding."""
    if not hex_rows:
        return ""

    encoded_rows: list[str] = []
    prev_row: str | None = None
    for raw_row in hex_rows:
        row = raw_row.strip().upper()
        if prev_row is not None and row == prev_row:
            encoded_rows.append(":")
        else:
            encoded_rows.append(_encode_gfa_row(row))
            prev_row = row
    return "\n".join(encoded_rows)


def _flatten_to_grayscale(img: Image.Image) -> Image.Image:
    """Composite any alpha/transparency onto white and return an 'L' image."""
    has_alpha = img.mode in ("RGBA", "LA", "PA") or (
        img.mode == "P" and "transparency" in img.info
    )
    if has_alpha:
        rgba = img.convert("RGBA")
        white_bg = Image.new("RGBA", rgba.size, (255, 255, 255, 255))
        return Image.alpha_composite(white_bg, rgba).convert("L")
    return img.convert("L")


def convert_image_bytes_to_gfa(
    raw_bytes: bytes,
    width_mm: float,
    height_mm: float,
    dpi: int,
    threshold: int = 128,
    dither: bool = False,
    max_bytes: int = 2 * 1024 * 1024,
) -> dict:
    """Convert raw image bytes into ZPL ^GFA RLE payload and PNG preview."""
    if not isinstance(raw_bytes, (bytes, bytearray)) or not raw_bytes:
        raise ValueError("Image payload must be non-empty bytes.")
    if len(raw_bytes) > max_bytes:
        raise ValueError(f"Image size {len(raw_bytes)} exceeds limit of {max_bytes} bytes.")

    if isinstance(dpi, bool) or dpi not in (203, 300):
        raise ValueError(f"DPI must be 203 or 300, got {dpi!r}.")
    width_val = float(width_mm)
    height_val = float(height_mm)
    if not math.isfinite(width_val) or width_val <= 0 or width_val > 300:
        raise ValueError("Image width_mm must be greater than 0 and at most 300.")
    if not math.isfinite(height_val) or height_val <= 0 or height_val > 400:
        raise ValueError("Image height_mm must be greater than 0 and at most 400.")

    w_dots = mm_to_dots(width_val, dpi)
    h_dots = mm_to_dots(height_val, dpi)
    if w_dots <= 0 or h_dots <= 0:
        raise ValueError("Target image dimensions must produce positive dot counts.")

    try:
        with Image.open(io.BytesIO(raw_bytes)) as opened:
            opened.load()
            gray = _flatten_to_grayscale(opened)
    except Exception as exc:
        raise ValueError(f"Invalid image data: {exc}") from exc

    resized = gray.resize((w_dots, h_dots), Image.Resampling.LANCZOS)
    if dither:
        mono = resized.convert("1", dither=Image.Dither.FLOYDSTEINBERG)
    else:
        mono = resized.point(lambda p: 255 if p >= threshold else 0, mode="1")

    bytes_per_row = math.ceil(w_dots / 8)
    total_bytes = bytes_per_row * h_dots
    raw_mono = mono.tobytes()

    rem_bits = w_dots % 8
    tail_mask = ((0xFF << (8 - rem_bits)) & 0xFF) if rem_bits else 0xFF

    hex_rows: list[str] = []
    for row_idx in range(h_dots):
        start = row_idx * bytes_per_row
        row_slice = bytearray(raw_mono[start : start + bytes_per_row])
        # Pillow mode "1" uses 1=white, 0=black; ZPL ^GFA uses 1=black, 0=white.
        for i in range(bytes_per_row):
            row_slice[i] ^= 0xFF
        row_slice[-1] &= tail_mask
        hex_rows.append(row_slice.hex().upper())

    gfa_data = encode_gfa_rle(hex_rows)

    preview_buf = io.BytesIO()
    mono.save(preview_buf, format="PNG")
    preview_b64 = base64.b64encode(preview_buf.getvalue()).decode("ascii")

    return {
        "gfa_data": gfa_data,
        "total_bytes": total_bytes,
        "bytes_per_row": bytes_per_row,
        "width_dots": w_dots,
        "height_dots": h_dots,
        "preview_png_base64": f"data:image/png;base64,{preview_b64}",
    }


def _compile_text_element(
    el: dict, x: int, y: int, w: int, h: int, rot: str, dpi: int
) -> str:
    font = str(el.get("font") or "0")
    fh = max(1, mm_to_dots(el.get("font_height_mm", 4.0), dpi))
    font_width_mm = el.get("font_width_mm")
    fw = "" if font_width_mm is None else str(max(1, mm_to_dots(font_width_mm, dpi)))
    align = str(el.get("align") or "L").upper()
    if align not in _VALID_ALIGNMENTS:
        raise ValueError(f"Invalid text alignment: {align!r}")
    valign = str(el.get("valign") or "T").upper()
    if valign not in _VALID_VALIGNS:
        raise ValueError(f"Invalid text vertical alignment: {valign!r}")
    max_lines = max(1, int(el.get("max_lines", 1) or 1))
    raw_content = "" if el.get("content") is None else str(el.get("content"))
    explicit_lines = max(1, len(raw_content.splitlines()) if raw_content else 1)
    line_count = min(max_lines, explicit_lines)
    text_h = fh * line_count
    spare = max(0, h - text_h)
    if valign == "M":
        v_offset = spare // 2
    elif valign == "B":
        v_offset = spare
    else:
        v_offset = 0

    if rot == "I":
        text_x, text_y = x, y + (spare - v_offset)
    elif rot == "R":
        text_x, text_y = x + (spare - v_offset), y
    elif rot == "B":
        text_x, text_y = x + v_offset, y
    else:
        text_x, text_y = x, y + v_offset

    is_reverse = bool(el.get("reverse"))
    reverse_cmd = "^FR" if is_reverse else ""
    compiled = _compile_content(raw_content, escape_zpl_text_value)
    text_cmd = f"^FO{text_x},{text_y}{reverse_cmd}^A{font}{rot},{fh},{fw}^FB{w},{max_lines},0,{align},0^FH\\^FD{compiled}^FS"
    if is_reverse:
        eff_w = max(1, w)
        eff_h = h if h > 0 else max(1, round(fh * max_lines * 1.15))
        if rot in ("R", "B"):
            box_w, box_h = eff_h, eff_w
        else:
            box_w, box_h = eff_w, eff_h
        box_t = max(1, min(box_w, box_h))
        bg_cmd = f"^FO{x},{y}^GB{box_w},{box_h},{box_t},B,0^FS"
        return f"{bg_cmd}\n{text_cmd}"
    return text_cmd


def _compile_barcode_1d_element(el: dict, x: int, y: int, h: int, rot: str) -> str:
    symbology = str(el.get("symbology") or "code128").lower()
    mw = int(el.get("module_width", 2) or 2)
    h_dots = max(1, h)
    show = "Y" if el.get("show_text", True) else "N"
    compiled = _compile_content(el.get("content", ""), sanitize_barcode_value)

    if symbology == "code128":
        bc_cmd = f"^BC{rot},{h_dots},{show},N,N"
    elif symbology == "ean13":
        bc_cmd = f"^BE{rot},{h_dots},{show},N"
    elif symbology == "code39":
        bc_cmd = f"^B3{rot},N,{h_dots},{show},N"
    else:
        raise ValueError(f"Unsupported 1D barcode symbology: {symbology!r}")

    return f"^FO{x},{y}^BY{mw}{bc_cmd}^FD{compiled}^FS"


def _compile_barcode_2d_element(el: dict, x: int, y: int, rot: str) -> str:
    symbology = str(el.get("symbology") or "qr").lower()
    mag = int(el.get("magnification", 4) or 4)
    compiled = _compile_content(el.get("content", ""), sanitize_barcode_value)

    if symbology == "qr":
        ec = str(el.get("error_correction") or "M").upper()
        if ec not in _VALID_QR_EC:
            raise ValueError(f"Invalid QR error correction level: {ec!r}")
        return f"^FO{x},{y}^BQ{rot},2,{mag}^FD{ec}A,{compiled}^FS"
    if symbology == "datamatrix":
        return f"^FO{x},{y}^BX{rot},{mag},200^FD{compiled}^FS"
    raise ValueError(f"Unsupported 2D barcode symbology: {symbology!r}")


def _compile_shape_element(el: dict, rot: str, dpi: int) -> str:
    x_mm = float(el.get("x", 0) or 0)
    y_mm = float(el.get("y", 0) or 0)
    w_mm = float(el.get("w", 0) or 0)
    h_mm = float(el.get("h", 0) or 0)
    if rot in ("R", "B"):
        eff_x_mm = max(0.0, x_mm + (w_mm - h_mm) / 2.0)
        eff_y_mm = max(0.0, y_mm + (h_mm - w_mm) / 2.0)
        x = mm_to_dots(eff_x_mm, dpi)
        y = mm_to_dots(eff_y_mm, dpi)
        w = mm_to_dots(h_mm, dpi)
        h = mm_to_dots(w_mm, dpi)
    else:
        x = mm_to_dots(x_mm, dpi)
        y = mm_to_dots(y_mm, dpi)
        w = mm_to_dots(w_mm, dpi)
        h = mm_to_dots(h_mm, dpi)

    filled = bool(el.get("filled", False))
    if filled:
        thickness = max(1, min(w, h))
    else:
        thickness = max(1, mm_to_dots(el.get("thickness_mm", 0.4), dpi))
    color = str(el.get("color") or "B").upper()
    if color not in _VALID_COLORS:
        raise ValueError(f"Invalid shape color: {color!r}")
    rounding = int(el.get("rounding", 0) or 0)
    reverse_cmd = "^FR" if el.get("reverse") else ""
    return f"^FO{x},{y}{reverse_cmd}^GB{w},{h},{thickness},{color},{rounding}^FS"


def _compile_image_element(el: dict, x: int, y: int) -> str:
    total_bytes = int(el.get("total_bytes", 0))
    bytes_per_row = int(el.get("bytes_per_row", 0))
    gfa_data = el.get("gfa_data", "")
    return f"^FO{x},{y}^GFA,{total_bytes},{total_bytes},{bytes_per_row},{gfa_data}^FS"


def compile_layout_to_zpl(
    layout: dict,
    width_mm: float,
    height_mm: float,
    dpi: int = 203,
    darkness: int | None = None,
    speed: int | None = None,
) -> str:
    """Compile a template layout dictionary into a deterministic ZPL string."""
    pw = mm_to_dots(width_mm, dpi)
    ll = mm_to_dots(height_mm, dpi)

    lines = ["^XA", "^CI28", f"^PW{pw}", f"^LL{ll}"]
    if darkness is not None:
        lines.append(f"^MD{int(darkness)}")
    if speed is not None:
        lines.append(f"^PR{int(speed)}")

    elements = (layout or {}).get("elements") or []
    for el in elements:
        el_type = el.get("type")
        x = mm_to_dots(el.get("x", 0), dpi)
        y = mm_to_dots(el.get("y", 0), dpi)
        w = mm_to_dots(el.get("w", 0), dpi)
        h = mm_to_dots(el.get("h", 0), dpi)
        rot = str(el.get("rotation") or "N").upper()
        if rot not in _VALID_ROTATIONS:
            raise ValueError(f"Invalid element rotation: {rot!r}")

        if el_type == "text":
            lines.append(_compile_text_element(el, x, y, w, h, rot, dpi))
        elif el_type == "barcode_1d":
            lines.append(_compile_barcode_1d_element(el, x, y, h, rot))
        elif el_type == "barcode_2d":
            lines.append(_compile_barcode_2d_element(el, x, y, rot))
        elif el_type in ("line", "box"):
            lines.append(_compile_shape_element(el, rot, dpi))
        elif el_type == "image":
            lines.append(_compile_image_element(el, x, y))
        else:
            raise ValueError(f"Unsupported element type: {el_type!r}")

    lines.append("^XZ")
    return "\n".join(lines)
