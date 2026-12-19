const DATA_TOKEN_RE = /\{data\.([A-Za-z_][A-Za-z0-9_.]*)\}/g;
const DATA_TOKEN_FULL_RE = /\{data\.[A-Za-z_][A-Za-z0-9_.]*\}/g;
const BARCODE_STRIP_RE = /[\r\n^~]/g;

const VALID_ROTATIONS = new Set(["N", "R", "I", "B"]);
const VALID_ALIGNMENTS = new Set(["L", "C", "R"]);
const VALID_VALIGNS = new Set(["T", "M", "B"]);
const VALID_QR_EC = new Set(["L", "M", "Q", "H"]);
const VALID_COLORS = new Set(["B", "W"]);

/**
 * Convert millimeters to printer dots at the given DPI, matching zpl_compiler.mm_to_dots.
 * @param {number} mm
 * @param {number} dpi
 * @returns {number}
 */
export function mmToDots(mm, dpi = 203) {
  return Math.round((Number(mm || 0) * Number(dpi || 203)) / 25.4);
}

function lookupPlaceholderPath(context, path) {
  if (!context || typeof context !== "object" || typeof path !== "string" || !path) {
    return { found: false, value: "" };
  }

  if (Object.prototype.hasOwnProperty.call(context, path)) {
    const direct = context[path];
    if (direct === null || direct === undefined) {
      return { found: true, value: "" };
    }
    if (typeof direct !== "object") {
      return { found: true, value: String(direct) };
    }
  }

  const parts = path.split(".");
  let current = context;
  for (const part of parts) {
    if (current === null || current === undefined || typeof current !== "object") {
      return { found: false, value: "" };
    }
    if (!Object.prototype.hasOwnProperty.call(current, part)) {
      return { found: false, value: "" };
    }
    current = current[part];
  }

  if (current === null || current === undefined || typeof current === "object") {
    return { found: true, value: "" };
  }
  return { found: true, value: String(current) };
}

/**
 * Resolve a dot-separated placeholder path against a preview context object.
 * Walks nested objects (e.g. `doc.x`, `bom.y`) as well as flat keys (`item_code`).
 * Returns `""` when missing.
 * @param {Record<string, any>} context
 * @param {string} path
 * @returns {string}
 */
export function resolvePlaceholderPath(context, path) {
  const { found, value } = lookupPlaceholderPath(context, path);
  return found ? value : "";
}

/**
 * Replace `{data.<path>}` placeholders in content using the resolved context.
 * @param {string} content
 * @param {Record<string, any>} context
 * @param {boolean} [fallbackToToken=false]
 * @returns {string}
 */
export function interpolateContent(content, context, fallbackToToken = false) {
  if (content === null || content === undefined) {
    return "";
  }
  const text = String(content);
  DATA_TOKEN_RE.lastIndex = 0;
  return text.replace(DATA_TOKEN_RE, (token, path) => {
    const { found, value } = lookupPlaceholderPath(context, path);
    if (!found) {
      return fallbackToToken ? token : "";
    }
    return value;
  });
}

function escapeZplTextValue(value) {
  let text = value === null || value === undefined ? "" : String(value);
  text = text.replace(/\\/g, "\\5C");
  text = text.replace(/\^/g, "\\5E");
  text = text.replace(/~/g, "\\7E");
  text = text.replace(/\r\n/g, "\\&").replace(/\n/g, "\\&").replace(/\r/g, "");
  return text;
}

function sanitizeBarcodeValue(value) {
  const text = value === null || value === undefined ? "" : String(value);
  return text.replace(BARCODE_STRIP_RE, "");
}

function compileContent(content, staticFn) {
  const text = content === null || content === undefined ? "" : String(content);
  const parts = [];
  let pos = 0;
  DATA_TOKEN_FULL_RE.lastIndex = 0;
  let match;
  while ((match = DATA_TOKEN_FULL_RE.exec(text)) !== null) {
    if (match.index > pos) {
      const staticSeg = text.slice(pos, match.index);
      parts.push(staticFn(staticSeg).replace(/\{/g, "{{").replace(/\}/g, "}}"));
    }
    parts.push(match[0]);
    pos = match.index + match[0].length;
  }
  if (pos < text.length) {
    const staticSeg = text.slice(pos);
    parts.push(staticFn(staticSeg).replace(/\{/g, "{{").replace(/\}/g, "}}"));
  }
  return parts.join("");
}

function compileTextElement(el, x, y, w, h, rot, dpi) {
  const font = String(el.font || "0");
  const fh = Math.max(1, mmToDots(el.font_height_mm ?? 4.0, dpi));
  const rawFw = el.font_width_mm;
  const fw =
    rawFw === null || rawFw === undefined || rawFw === ""
      ? ""
      : String(Math.max(1, mmToDots(rawFw, dpi)));
  const rawAlign = String(el.align || "L").toUpperCase();
  const align = VALID_ALIGNMENTS.has(rawAlign) ? rawAlign : "L";
  const rawValign = String(el.valign || "T").toUpperCase();
  const valign = VALID_VALIGNS.has(rawValign) ? rawValign : "T";
  const maxLines = Math.max(1, parseInt(el.max_lines ?? 1, 10) || 1);
  const rawContent = el.content === null || el.content === undefined ? "" : String(el.content);
  const explicitLines = rawContent ? Math.max(1, rawContent.split(/\r\n|\n|\r/).length) : 1;
  const lineCount = Math.min(maxLines, explicitLines);
  const textH = fh * lineCount;
  const spare = Math.max(0, h - textH);
  let vOffset = 0;
  if (valign === "M") {
    vOffset = Math.floor(spare / 2);
  } else if (valign === "B") {
    vOffset = spare;
  }

  let textX = x;
  let textY = y + vOffset;
  if (rot === "I") {
    textX = x;
    textY = y + (spare - vOffset);
  } else if (rot === "R") {
    textX = x + (spare - vOffset);
    textY = y;
  } else if (rot === "B") {
    textX = x + vOffset;
    textY = y;
  }

  const isReverse = Boolean(el.reverse);
  const reverseCmd = isReverse ? "^FR" : "";
  const compiled = compileContent(rawContent, escapeZplTextValue);
  const textCmd = `^FO${textX},${textY}${reverseCmd}^A${font}${rot},${fh},${fw}^FB${w},${maxLines},0,${align},0^FH\\^FD${compiled}^FS`;
  if (isReverse) {
    const effW = Math.max(1, w);
    const effH = h > 0 ? h : Math.max(1, Math.round(fh * maxLines * 1.15));
    const boxW = rot === "R" || rot === "B" ? effH : effW;
    const boxH = rot === "R" || rot === "B" ? effW : effH;
    const boxT = Math.max(1, Math.min(boxW, boxH));
    const bgCmd = `^FO${x},${y}^GB${boxW},${boxH},${boxT},B,0^FS`;
    return `${bgCmd}\n${textCmd}`;
  }
  return textCmd;
}

function compileBarcode1dElement(el, x, y, h, rot) {
  const symbology = String(el.symbology || "code128").toLowerCase();
  const mw = parseInt(el.module_width ?? 2, 10) || 2;
  const hDots = Math.max(1, h);
  const show = (el.show_text ?? true) ? "Y" : "N";
  const compiled = compileContent(el.content ?? "", sanitizeBarcodeValue);

  let bcCmd;
  if (symbology === "code128") {
    bcCmd = `^BC${rot},${hDots},${show},N,N`;
  } else if (symbology === "ean13") {
    bcCmd = `^BE${rot},${hDots},${show},N`;
  } else if (symbology === "code39") {
    bcCmd = `^B3${rot},N,${hDots},${show},N`;
  } else {
    throw new Error(`Unsupported 1D barcode symbology: ${symbology}`);
  }

  return `^FO${x},${y}^BY${mw}${bcCmd}^FD${compiled}^FS`;
}

function compileBarcode2dElement(el, x, y, rot) {
  const symbology = String(el.symbology || "qr").toLowerCase();
  const mag = parseInt(el.magnification ?? 4, 10) || 4;
  const compiled = compileContent(el.content ?? "", sanitizeBarcodeValue);

  if (symbology === "qr") {
    const rawEc = String(el.error_correction || "M").toUpperCase();
    const ec = VALID_QR_EC.has(rawEc) ? rawEc : "M";
    return `^FO${x},${y}^BQ${rot},2,${mag}^FD${ec}A,${compiled}^FS`;
  }
  if (symbology === "datamatrix") {
    return `^FO${x},${y}^BX${rot},${mag},200^FD${compiled}^FS`;
  }
  throw new Error(`Unsupported 2D barcode symbology: ${symbology}`);
}

function compileShapeElement(el, rot, dpi) {
  const xMm = Number(el.x ?? 0);
  const yMm = Number(el.y ?? 0);
  const wMm = Number(el.w ?? 0);
  const hMm = Number(el.h ?? 0);
  let x;
  let y;
  let w;
  let h;
  if (rot === "R" || rot === "B") {
    const effXMm = Math.max(0, xMm + (wMm - hMm) / 2);
    const effYMm = Math.max(0, yMm + (hMm - wMm) / 2);
    x = mmToDots(effXMm, dpi);
    y = mmToDots(effYMm, dpi);
    w = mmToDots(hMm, dpi);
    h = mmToDots(wMm, dpi);
  } else {
    x = mmToDots(xMm, dpi);
    y = mmToDots(yMm, dpi);
    w = mmToDots(wMm, dpi);
    h = mmToDots(hMm, dpi);
  }

  const filled = Boolean(el.filled);
  const thickness = filled
    ? Math.max(1, Math.min(w, h))
    : Math.max(1, mmToDots(el.thickness_mm ?? 0.4, dpi));
  const rawColor = String(el.color || "B").toUpperCase();
  const color = VALID_COLORS.has(rawColor) ? rawColor : "B";
  const rounding = parseInt(el.rounding ?? 0, 10) || 0;
  const reverseCmd = el.reverse ? "^FR" : "";
  return `^FO${x},${y}${reverseCmd}^GB${w},${h},${thickness},${color},${rounding}^FS`;
}

function compileImageElement(el, x, y) {
  const totalBytes = parseInt(el.total_bytes ?? 0, 10) || 0;
  const bytesPerRow = parseInt(el.bytes_per_row ?? 0, 10) || 0;
  const gfaData = el.gfa_data ?? "";
  return `^FO${x},${y}^GFA,${totalBytes},${totalBytes},${bytesPerRow},${gfaData}^FS`;
}

/**
 * Pure JS mirror of `zpl_compiler.compile_layout_to_zpl` for instant Raw ZPL preview.
 * @param {{ elements?: Array<Record<string, any>> }} layout
 * @param {{ label_width_mm?: number, label_height_mm?: number, dpi?: number, print_darkness?: number|null, print_speed?: number|null }} meta
 * @returns {string}
 */
export function compileZplPreview(layout = {}, meta = {}) {
  const widthMm = meta?.label_width_mm ?? 100;
  const heightMm = meta?.label_height_mm ?? 50;
  const dpi = Number(meta?.dpi || 203);

  const pw = mmToDots(widthMm, dpi);
  const ll = mmToDots(heightMm, dpi);

  const lines = ["^XA", "^CI28", `^PW${pw}`, `^LL${ll}`];

  const darkness = meta?.print_darkness;
  if (darkness !== null && darkness !== undefined && darkness !== "" && Number(darkness) > 0) {
    lines.push(`^MD${Math.trunc(Number(darkness))}`);
  }

  const speed = meta?.print_speed;
  if (speed !== null && speed !== undefined && speed !== "" && Number(speed) > 0) {
    lines.push(`^PR${Math.trunc(Number(speed))}`);
  }

  const elements = Array.isArray(layout?.elements) ? layout.elements : [];
  for (const el of elements) {
    if (!el || typeof el !== "object") {
      continue;
    }
    const elType = el.type;
    const x = mmToDots(el.x ?? 0, dpi);
    const y = mmToDots(el.y ?? 0, dpi);
    const w = mmToDots(el.w ?? 0, dpi);
    const h = mmToDots(el.h ?? 0, dpi);
    const rawRot = String(el.rotation || "N").toUpperCase();
    const rot = VALID_ROTATIONS.has(rawRot) ? rawRot : "N";

    if (elType === "text") {
      lines.push(compileTextElement(el, x, y, w, h, rot, dpi));
    } else if (elType === "barcode_1d") {
      lines.push(compileBarcode1dElement(el, x, y, h, rot));
    } else if (elType === "barcode_2d") {
      lines.push(compileBarcode2dElement(el, x, y, rot));
    } else if (elType === "line" || elType === "box") {
      lines.push(compileShapeElement(el, rot, dpi));
    } else if (elType === "image") {
      lines.push(compileImageElement(el, x, y));
    } else {
      throw new Error(`Unsupported element type: ${elType}`);
    }
  }

  lines.push("^XZ");
  return lines.join("\n");
}
