# KTA Zebra Görsel Şablon Editörü Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a zero-ZPL visual label design editor (`kta_zebra_designer`) for `KTA Zebra Templates` with simultaneous 0 ms live preview, no-code multi-table ERPNext data binding, deterministic JSON→ZPL compilation, and 100% backward compatibility with `ZebraPrinterManager.format_data()`.

**Architecture:** Extend `KTA Zebra Templates` with optional visual layout/data-source JSON fields (widening `zebra_template` to `Long Text` while keeping existing records in `Raw ZPL` mode), add a deterministic `zpl_compiler.py` (with Pillow `^GFA` ASCII RLE encoding) and declarative ORM `data_resolver.py` behind `System Manager`-gated `designer_api.py` endpoints, and mount a full-screen Vue 3 Desk Page (`kta_zebra_designer`) built via Frappe's built-in `esbuild` using `jsbarcode` (1D) and bundled `bwip-js` (2D QR/DataMatrix) with zero runtime external network calls.

**Tech Stack:** Frappe v15, Python 3.11, Pillow (built-in), Vue 3 + `esbuild` (Frappe built-in), `jsbarcode` (Frappe built-in), `bwip-js` (local npm build dependency bundled into `zebra-designer.bundle.js`), `unittest` / `FrappeTestCase`, Node 22 `node --test`.

**Spec:** `docs/superpowers/specs/2026-12-19-zebra-visual-template-editor-design.md`

**Test & Build Environment:** All `bench` commands run inside Docker container `erpnext-dev-frappe-1` as user `frappe` at `/home/frappe/frappe-bench` on site `development.localhost`:
- Python tests: `docker exec -u frappe erpnext-dev-frappe-1 bash -c "cd /home/frappe/frappe-bench && bench --site development.localhost run-tests --app kta_system_utils --module <dotted_module>"`
- Migrate: `docker exec -u frappe erpnext-dev-frappe-1 bash -c "cd /home/frappe/frappe-bench && bench --site development.localhost migrate"`
- Frontend build: `docker exec -u frappe erpnext-dev-frappe-1 bash -c "cd /home/frappe/frappe-bench && bench build --app kta_system_utils"`
- JS unit tests: `docker exec -u frappe erpnext-dev-frappe-1 bash -c "cd /home/frappe/frappe-bench/apps/kta_system_utils && node --test kta_system_utils/public/zebra-designer/tests/*.test.mjs"`

## Global Constraints

- Platform: Frappe v15 + ERPNext (`required_apps = ["frappe", "erpnext"]`); `kta_system_utils` must NEVER depend on `erpnextkta`.
- Zero external runtime network calls (no Labelary API, no external CDNs; all preview rendering runs locally in browser or backend).
- Pure label design editor: do NOT inject print buttons into other ERPNext DocType forms/list views.
- Existing `KTA Zebra Templates` records stay `editor_mode = "Raw ZPL"` by default; `ZebraPrinterManager.format_data()` stays pure (zero DB queries) and never mutates runtime values on `Raw ZPL` templates.
- All layout coordinates and dimensions are stored in `mm` and converted to dots via `round(mm * dpi / 25.4)` (`dpi` ∈ `{203, 300}`).
- All compiled ZPL emits `^CI28` (UTF-8 for Turkish `ğüşıöçĞÜŞİÖÇ`), uses `^FH\` hex escaping for text elements, and strips `\r`, `\n`, `^`, `~` in barcode values.
- All designer endpoints and page access require `System Manager` role; all ORM data queries check read permissions and fail closed (`PermissionError`); never use `eval()` or raw SQL.
- Commits must satisfy `commitlint.config.js` (Conventional Commits: `feat(zebra): ...`, `test(zebra): ...`, `build(zebra): ...`, `docs(zebra): ...`).

## Review Focus

1. **Circular or deep join chains (`doc → a → b → a` or >15 joins):** `validate_data_sources()` / `resolve_context()` must reject cycles, unknown `source_alias`, and >15 joins with `frappe.ValidationError` instead of recursing infinitely or hammering the DB. *(Pinned in Task 3)*
2. **Missing/null link values or empty lookup results (`bom_no = None`, no matching `Item Barcode`):** Resolver must bind `{}` for that alias so `{data.bom.custom_musteri_indeksi_no}` renders as `""` instead of raising `AttributeError`/`KeyError`. *(Pinned in Task 3)*
3. **Runtime values containing ZPL control chars (`^`, `~`, `\`, `\r`, `\n`) or literal `{braces}`:** `render_template()` must escape text fields via `^FH\` (`\`→`\5C`, `^`→`\5E`, `~`→`\7E`), strip control chars in barcodes, and never double-format substituted `{braces}`, while `format_data()` on `Raw ZPL` leaves values untouched. *(Pinned in Task 1 & Task 3)*
4. **Large high-DPI logo (`50×50 mm @ 300 DPI`) and corrupt/oversized (>2 MB) uploads:** `zebra_template` (`Long Text`) must save RLE-compressed `^GFA` payloads without 64 KB truncation, and `convert_image_to_gfa()` must reject >2 MB or non-image payloads with `frappe.ValidationError`. *(Pinned in Task 1, Task 2 & Task 4)*
5. **Unauthorized caller on `designer_api` or unauthorized DocType in `resolve_template_data` / `preview_template_data`:** Non-`System Manager` calls to `designer_api` and reads against unauthorized primary/joined DocTypes must raise `frappe.PermissionError` (fail-closed, never silent empty data). *(Pinned in Task 3 & Task 4)*

---

## File Map

| File | Responsibility |
|---|---|
| `kta_system_utils/kta_zebra_utils/zpl_compiler.py` | `mm_to_dots`, static/dynamic ZPL escaping, Pillow `^GFA` RLE image encoder, deterministic `layout_json` → ZPL compiler |
| `kta_system_utils/kta_zebra_utils/doctype/kta_zebra_templates/kta_zebra_templates.json` | Widen `zebra_template` to `Long Text`, add visual metadata & JSON fields |
| `kta_system_utils/kta_zebra_utils/doctype/kta_zebra_templates/kta_zebra_templates.py` | Auto-compile `layout_json` → `zebra_template` in `validate()`, clear caches in `on_update()` |
| `kta_system_utils/kta_zebra_utils/doctype/kta_zebra_templates/kta_zebra_templates.js` | "Görsel Editörde Aç" button + `Raw ZPL` overwrite warning / duplicate-as-visual action |
| `kta_system_utils/kta_zebra_utils/data_resolver.py` | Schema inspection, declarative join/lookup/child-table/computed/sys/manual-variable resolver, `render_template` |
| `kta_system_utils/kta_zebra_utils/printer_manager.py` | Recursive `CleanDataWrapper` for nested dicts; delegate `resolve_template_data` & `render_template` |
| `kta_system_utils/kta_zebra_utils/designer_api.py` | 6 `System Manager`-gated whitelisted endpoints for the visual designer |
| `package.json` | Add `bwip-js` for offline bundled QR/DataMatrix canvas preview |
| `kta_system_utils/kta_zebra_utils/page/kta_zebra_designer/*` | Frappe Desk Page shell mounting `zebra-designer.bundle.js` full-width |
| `kta_system_utils/public/zebra-designer/utils/zplPreview.js` | Pure JS mm/dot helpers, placeholder resolution, client-side live ZPL preview builder |
| `kta_system_utils/public/zebra-designer/utils/history.js` | 50-step Undo/Redo command stack |
| `kta_system_utils/public/zebra-designer/composables/useDesignerState.js` | Reactive state, element ops, snap/guides, API load/save/preview/test-print |
| `kta_system_utils/public/zebra-designer/components/*.vue` | `TopToolbar`, `LeftSidebar`, `DataSourcePanel`, `DesignCanvas`, `LivePreviewCanvas`, `PropertiesPanel` |
| `kta_system_utils/public/zebra-designer/App.vue` & `zebra-designer.bundle.js` | Root 3-column layout, keyboard shortcuts, Vue mount entry |
| `kta_system_utils/kta_zebra_utils/tests/test_*.py` & `public/zebra-designer/tests/designer_utils.test.mjs` | Unit & integration tests per subsystem |

---

### Task 1: ZPL Compiler & Pillow `^GFA` RLE Image Encoder

**Files:**
- Create: `kta_system_utils/kta_zebra_utils/zpl_compiler.py`
- Test: `kta_system_utils/kta_zebra_utils/tests/test_zpl_compiler.py`

**Interfaces:**
- Consumes: Python `PIL.Image` (Pillow, Frappe built-in), `math`, `io`, `base64`, `re`.
- Produces (in `kta_system_utils.kta_zebra_utils.zpl_compiler`):
  - `mm_to_dots(mm: float, dpi: int) -> int`
  - `escape_zpl_text_value(value: str) -> str` (hex-escapes `\`→`\5C`, `^`→`\5E`, `~`→`\7E`, `\r\n`/`\n`→`\&` for `^FH\`)
  - `sanitize_barcode_value(value: str) -> str` (strips `\r`, `\n`, `^`, `~`)
  - `encode_gfa_rle(hex_rows: list[str]) -> str` (ZPL ASCII RLE compression using repeat counts `G..Z`/`g..z`, `,` all-zero remainder, `!` all-one remainder, `:` identical previous row)
  - `convert_image_bytes_to_gfa(raw_bytes: bytes, width_mm: float, height_mm: float, dpi: int, threshold: int = 128, dither: bool = False, max_bytes: int = 2 * 1024 * 1024) -> dict` → `{"gfa_data": str, "total_bytes": int, "bytes_per_row": int, "width_dots": int, "height_dots": int, "preview_png_base64": str}`
  - `compile_layout_to_zpl(layout: dict, width_mm: float, height_mm: float, dpi: int = 203, darkness: int | None = None, speed: int | None = None) -> str`

**Pinned `layout` element schema (shared by Tasks 1, 2, 5, 6, 7):**
- Common fields on every element: `id` (str), `type` (`"text" | "barcode_1d" | "barcode_2d" | "line" | "box" | "image"`), `x` (mm), `y` (mm), `w` (mm), `h` (mm), `rotation` (`"N" | "R" | "I" | "B"`, default `"N"`).
- `text`: `content` (str, may mix static text + `{data.<path>}`), `font` (`"0" | "D" | "E"`, default `"0"`), `font_height_mm` (float, default `4.0`), `font_width_mm` (float | None), `align` (`"L" | "C" | "R"`, default `"L"`), `max_lines` (int, default `1`), `reverse` (bool, default `False`).
- `barcode_1d`: `symbology` (`"code128" | "ean13" | "code39"`, default `"code128"`), `content` (str), `module_width` (int 1–5, default `2`), `show_text` (bool, default `True`).
- `barcode_2d`: `symbology` (`"qr" | "datamatrix"`, default `"qr"`), `content` (str), `magnification` (int 2–10, default `4`), `error_correction` (`"L" | "M" | "Q" | "H"`, default `"M"`).
- `line` / `box`: `thickness_mm` (float, default `0.4`), `color` (`"B" | "W"`, default `"B"`), `filled` (bool, default `False`), `rounding` (int 0–8, default `0`), `reverse` (bool, default `False`).
- `image`: `gfa_data` (str), `total_bytes` (int), `bytes_per_row` (int), `threshold` (int), `dither` (bool), `preview_png_base64` (str).

- [ ] **Step 1: Write failing tests in `kta_system_utils/kta_zebra_utils/tests/test_zpl_compiler.py`**

```python
import io
import unittest
from PIL import Image
from kta_system_utils.kta_zebra_utils.zpl_compiler import (
    compile_layout_to_zpl,
    convert_image_bytes_to_gfa,
    encode_gfa_rle,
    escape_zpl_text_value,
    mm_to_dots,
    sanitize_barcode_value,
)

class TestZplCompiler(unittest.TestCase):
    def test_mm_to_dots_203_and_300_dpi(self):
        self.assertEqual(mm_to_dots(100, 203), 799)
        self.assertEqual(mm_to_dots(50, 203), 400)
        self.assertEqual(mm_to_dots(100, 300), 1181)

    def test_compile_header_and_all_element_types(self):
        layout = {
            "elements": [
                {"id": "t1", "type": "text", "x": 10, "y": 5, "w": 60, "h": 8, "content": "LOT {kod}: {data.doc.batch_no}", "font": "0", "font_height_mm": 4, "align": "C", "max_lines": 2, "rotation": "N", "reverse": True},
                {"id": "b1", "type": "barcode_1d", "x": 10, "y": 15, "w": 50, "h": 12, "symbology": "code128", "content": "{data.doc.sut_barcode}", "module_width": 2, "show_text": True, "rotation": "N"},
                {"id": "q1", "type": "barcode_2d", "x": 70, "y": 10, "w": 20, "h": 20, "symbology": "qr", "content": "{data.doc.name}", "magnification": 5, "error_correction": "Q"},
                {"id": "d1", "type": "barcode_2d", "x": 70, "y": 32, "w": 15, "h": 15, "symbology": "datamatrix", "content": "{data.item.item_code}", "magnification": 4},
                {"id": "x1", "type": "box", "x": 2, "y": 2, "w": 96, "h": 46, "thickness_mm": 0.5, "color": "B", "filled": False, "rounding": 2},
                {"id": "i1", "type": "image", "x": 5, "y": 35, "w": 10, "h": 10, "gfa_data": "FF00", "total_bytes": 2, "bytes_per_row": 1},
            ]
        }
        zpl = compile_layout_to_zpl(layout, width_mm=100, height_mm=50, dpi=203, darkness=15, speed=4)
        self.assertTrue(zpl.startswith("^XA\n^CI28\n^PW799\n^LL400\n^MD15\n^PR4\n"))
        self.assertTrue(zpl.endswith("^XZ"))
        # Literal {kod} escaped to {{kod}}, binding {data.doc.batch_no} preserved
        self.assertIn("^FR", zpl)
        self.assertIn("^FH\\^FDLOT {{kod}}: {data.doc.batch_no}^FS", zpl)
        self.assertIn("^BY2^BCN,", zpl)
        self.assertIn("^BQN,2,5^FDQA,{data.doc.name}^FS", zpl)
        self.assertIn("^BXN,4,200^FD{data.item.item_code}^FS", zpl)
        self.assertIn("^GB", zpl)
        self.assertIn("^GFA,2,2,1,FF00^FS", zpl)

    def test_static_and_dynamic_zpl_escaping(self):
        self.assertEqual(escape_zpl_text_value("A^B~C\\D\nE"), "A\\5EB\\7EC\\5CD\\&E")
        self.assertEqual(sanitize_barcode_value("AB^CD~12\r\n34"), "ABCD1234")
        zpl = compile_layout_to_zpl(
            {"elements": [{"id": "t", "type": "text", "x": 0, "y": 0, "w": 40, "h": 5, "content": "5^2~{bad}"}]},
            50, 25, 203,
        )
        self.assertIn("^FH\\^FD5\\5E2\\7E{{bad}}^FS", zpl)

    def test_encode_gfa_rle_and_convert_large_logo_and_oversized_rejection(self):
        self.assertEqual(encode_gfa_rle(["00000000", "00000000", "FFFFFFFF"]), ",\n:\n!")
        buf = io.BytesIO()
        Image.new("RGB", (200, 200), "white").save(buf, format="PNG")
        res = convert_image_bytes_to_gfa(buf.getvalue(), width_mm=50, height_mm=50, dpi=300)
        self.assertGreater(res["total_bytes"], 0)
        self.assertLess(len(res["gfa_data"]), res["total_bytes"])  # RLE shrinks blank image dramatically
        self.assertTrue(res["preview_png_base64"].startswith("data:image/png;base64,"))
        with self.assertRaises(ValueError):
            convert_image_bytes_to_gfa(b"x" * (2 * 1024 * 1024 + 1), 20, 20, 203)
        with self.assertRaises(ValueError):
            convert_image_bytes_to_gfa(b"not-an-image", 20, 20, 203)
```

- [ ] **Step 2: Run test to verify it fails**

Run: `docker exec -u frappe erpnext-dev-frappe-1 bash -c "cd /home/frappe/frappe-bench && bench --site development.localhost run-tests --app kta_system_utils --module kta_system_utils.kta_zebra_utils.tests.test_zpl_compiler"`
Expected: FAIL (`ModuleNotFoundError: No module named 'kta_system_utils.kta_zebra_utils.zpl_compiler'`).

- [ ] **Step 3: Implement `kta_system_utils/kta_zebra_utils/zpl_compiler.py`**

Implement every exported function in the Interfaces block:
- Parse `content` by matching valid `{data.<identifier_path>}` tokens via regex `r"\{data\.[A-Za-z_][A-Za-z0-9_.]*\}"`; split around matches so static segments escape `{`/`}` → `{{`/`}}` and apply `escape_zpl_text_value` (for `text`) or `sanitize_barcode_value` (for barcodes), while `{data.*}` placeholders pass through verbatim.
- For `text`: emit `^FO{x},{y}` + optional `^FR` + `^A{font}{rot},{fh},{fw}` + `^FB{w},{max_lines},0,{align},0` + `^FH\^FD{compiled}^FS`.
- For `barcode_1d`: emit `^FO{x},{y}^BY{mw}` + (`^BC{rot},{h},{show},N,N` for `code128`, `^BE{rot},{h},{show},N` for `ean13`, `^B3{rot},N,{h},{show},N` for `code39`) + `^FD{compiled}^FS`.
- For `barcode_2d`: for `qr` emit `^FO{x},{y}^BQ{rot},2,{mag}^FD{ec}A,{compiled}^FS` (where `ec` ∈ `{"L","M","Q","H"}`); for `datamatrix` emit `^FO{x},{y}^BX{rot},{mag},200^FD{compiled}^FS`.
- For `line` / `box`: compute `thickness = min(w_dots, h_dots)` when `filled=True`, else `max(1, mm_to_dots(thickness_mm, dpi))`; emit `^FO{x},{y}` + optional `^FR` + `^GB{w},{h},{thickness},{color},{rounding}^FS`.
- For `image`: emit `^FO{x},{y}^GFA,{total_bytes},{total_bytes},{bytes_per_row},{gfa_data}^FS`.
- For `encode_gfa_rle`: ZPL repeat-count encoding (`1–19` → `G–Y`, `20–400` step 20 → `g–z`, trailing zeros → `,`, trailing Fs → `!`, identical row to previous → `:`).
- For `convert_image_bytes_to_gfa`: validate `len(raw_bytes) <= max_bytes`, open with Pillow (raising `ValueError` on invalid image), composite alpha onto white background, resize to `(w_dots, h_dots)`, convert to 1-bit monochrome using `dither` (`Image.Dither.FLOYDSTEINBERG`) or `threshold`, invert bits so black pixel = `1` in ZPL bitmap, pack into `bytes_per_row = ceil(w_dots / 8)` hex rows, RLE-encode, and return monochrome PNG data URI in `preview_png_base64`.

- [ ] **Step 4: Run test to verify it passes**

Run: `docker exec -u frappe erpnext-dev-frappe-1 bash -c "cd /home/frappe/frappe-bench && bench --site development.localhost run-tests --app kta_system_utils --module kta_system_utils.kta_zebra_utils.tests.test_zpl_compiler"`
Expected: PASS (`Ran 4 tests ... OK`).

- [ ] **Step 5: Commit**

```powershell
git add kta_system_utils/kta_zebra_utils/zpl_compiler.py kta_system_utils/kta_zebra_utils/tests/test_zpl_compiler.py
git commit -m "feat(zebra): add deterministic ZPL compiler and Pillow GFA RLE encoder"
```

---

### Task 2: `KTA Zebra Templates` Schema Extension, `validate()` Sync & Form UX

**Files:**
- Modify: `kta_system_utils/kta_zebra_utils/doctype/kta_zebra_templates/kta_zebra_templates.json`
- Modify: `kta_system_utils/kta_zebra_utils/doctype/kta_zebra_templates/kta_zebra_templates.py`
- Modify: `kta_system_utils/kta_zebra_utils/doctype/kta_zebra_templates/kta_zebra_templates.js`
- Test: `kta_system_utils/kta_zebra_utils/doctype/kta_zebra_templates/test_kta_zebra_templates.py`

**Interfaces:**
- Consumes: `zpl_compiler.compile_layout_to_zpl` (Task 1).
- Produces:
  - `KTA Zebra Templates` DocType fields: `zebra_template` (`Long Text`), `editor_mode` (`Select: Raw ZPL\nVisual`, default `Raw ZPL`), `primary_doctype` (`Link: DocType`), `label_width_mm` (`Float`, default `100`), `label_height_mm` (`Float`, default `50`), `dpi` (`Select: 203\n300`, default `203`), `print_darkness` (`Int`), `print_speed` (`Int`), `layout_json` (`Long Text`), `data_sources_json` (`Long Text`).
  - Cache keys cleared on `on_update()`: `f"kta_zebra_template_{self.name}"` and `f"kta_zebra_template_meta_{self.name}"`.
  - Form button **"Görsel Editörde Aç"** navigating to `/app/kta-zebra-designer?template=<name>`.

- [ ] **Step 1: Write failing tests in `test_kta_zebra_templates.py`**

```python
import json
import frappe
from frappe.tests.utils import FrappeTestCase

class TestKTAZebraTemplates(FrappeTestCase):
    def tearDown(self):
        for name in ("_Test Raw ZPL", "_Test Visual ZPL", "_Test Big Logo ZPL"):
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
        layout = {"elements": [{"id": "t1", "type": "text", "x": 5, "y": 5, "w": 40, "h": 6, "content": "{data.doc.name}"}]}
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
```

- [ ] **Step 2: Run test to verify it fails**

Run: `docker exec -u frappe erpnext-dev-frappe-1 bash -c "cd /home/frappe/frappe-bench && bench --site development.localhost run-tests --app kta_system_utils --module kta_system_utils.kta_zebra_utils.doctype.kta_zebra_templates.test_kta_zebra_templates"`
Expected: FAIL (`AttributeError` / missing `editor_mode` / truncation).

- [ ] **Step 3: Update `kta_zebra_templates.json`, `kta_zebra_templates.py`, and `kta_zebra_templates.js`, then run migrate**

- In `kta_zebra_templates.json`: change `zebra_template` `fieldtype` from `"Text"` to `"Long Text"`; add `editor_mode`, `primary_doctype`, `label_width_mm`, `label_height_mm`, `dpi`, `print_darkness`, `print_speed`, and collapsible section containing `layout_json` and `data_sources_json` (all with exact names/types/defaults from spec §5.1).
- In `kta_zebra_templates.py`: implement `validate()` (parse `layout_json` when `editor_mode == "Visual"` and `layout_json` is truthy; validate numeric bounds `label_width_mm > 0`, `label_height_mm > 0`, `dpi in ("203", "300")`, optional `print_darkness` `0–30`, `print_speed` `2–12`; call `compile_layout_to_zpl` into `self.zebra_template`) and extend `on_update()` to delete both `kta_zebra_template_{self.name}` and `kta_zebra_template_meta_{self.name}`.
- In `kta_zebra_templates.js`: on `refresh(frm)` when `!frm.is_new()`, add primary button **"Görsel Editörde Aç"**. If `frm.doc.editor_mode === "Raw ZPL"` and `frm.doc.zebra_template` is non-empty, open a Frappe confirm/action dialog warning that saving in Visual mode will overwrite the existing raw ZPL, offering **"Kopya Oluşturup Görsel Aç"** (calls `frappe.copy_doc` or creates a copy via `frappe.call` and routes to `/app/kta-zebra-designer?template=<copy_name>`) or **"Yine de Aç"** (routes to `/app/kta-zebra-designer?template=<frm.doc.name>`).
- Run migrate: `docker exec -u frappe erpnext-dev-frappe-1 bash -c "cd /home/frappe/frappe-bench && bench --site development.localhost migrate"`

- [ ] **Step 4: Run test to verify it passes**

Run: `docker exec -u frappe erpnext-dev-frappe-1 bash -c "cd /home/frappe/frappe-bench && bench --site development.localhost run-tests --app kta_system_utils --module kta_system_utils.kta_zebra_utils.doctype.kta_zebra_templates.test_kta_zebra_templates"`
Expected: PASS (`Ran 3 tests ... OK`).

- [ ] **Step 5: Commit**

```powershell
git add kta_system_utils/kta_zebra_utils/doctype/kta_zebra_templates/
git commit -m "feat(zebra): extend KTA Zebra Templates schema and form launcher for visual mode"
```

---

### Task 3: Recursive `CleanDataWrapper` & Multi-Table Data Resolver

**Files:**
- Create: `kta_system_utils/kta_zebra_utils/data_resolver.py`
- Modify: `kta_system_utils/kta_zebra_utils/printer_manager.py:465-495`
- Test: `kta_system_utils/kta_zebra_utils/tests/test_data_resolver.py`

**Interfaces:**
- Consumes: `ZebraPrinterManager.format_data`, `ZebraPrinterManager.format_qty`, `zpl_compiler.escape_zpl_text_value`, `zpl_compiler.sanitize_barcode_value`.
- Produces:
  - In `printer_manager.py`:
    - `CleanDataWrapper` (exported at module level or class helper; wraps nested `dict` values recursively, returns `""` on missing/None).
    - `ZebraPrinterManager.resolve_template_data(template_name: str, docname: str | None = None, extra_data: dict | None = None, ignore_permissions: bool = False) -> dict | list[dict]`
    - `ZebraPrinterManager.render_template(template_name: str, docname: str | None = None, extra_data: dict | None = None, ignore_permissions: bool = False) -> str | list[str]`
  - In `data_resolver.py`:
    - `MAX_JOINS = 15`, `ALLOWED_OPERATORS = {"=", "!=", "like", "in"}`, `RESERVED_ALIASES = {"doc", "row", "sys", "calc"}`
    - `validate_data_sources(data_sources: dict) -> dict`
    - `get_doctype_schema(doctype: str) -> dict` → `{"doctype": str, "fields": list[dict], "link_fields": list[dict], "table_fields": list[dict]}`
    - `resolve_context(data_sources: dict, docname: str | None = None, row_index: int | None = None, extra_data: dict | None = None, ignore_permissions: bool = False) -> dict | list[dict]`
    - `render_zpl_with_context(zpl_template: str, context: dict, sanitize_dynamic: bool = True) -> str`

- [ ] **Step 1: Write failing tests in `kta_system_utils/kta_zebra_utils/tests/test_data_resolver.py`**

Cover all of the following assertions:
1. `test_clean_data_wrapper_supports_flat_and_nested_dicts_and_missing_keys`: verifies `ZebraPrinterManager.format_data` keeps flat `{data.item_code}` untouched AND resolves `{data.doc.name}`, `{data.bom.missing}` → `""`, without touching runtime `^`/`~` on `Raw ZPL` templates.
2. `test_validate_data_sources_rejects_cycles_unknown_alias_reserved_alias_and_over_15_joins`:
   - cycle (`a` depends on `b`, `b` depends on `a`) → raises `frappe.ValidationError`
   - `source_alias` not yet defined / unknown → raises `frappe.ValidationError`
   - join alias in `{"doc", "row", "sys", "calc"}` → raises `frappe.ValidationError`
   - 16 joins → raises `frappe.ValidationError`
   - disallowed filter operator (`"sql"` / `"regex"`) → raises `frappe.ValidationError`.
3. `test_resolve_link_lookup_child_table_sys_and_computed_fields`:
   - Uses real Frappe DocTypes (`User` as `primary_doctype` or mocked `frappe.get_doc`/`frappe.get_all` + real `User` record `"Administrator"` with `Has Role` child table): verifies `doc.*`, chained `link` join, `lookup` join, `child_table` iteration (both `row_index=0` single dict + `row_index=None` list of dicts), `sys.print_date`/`sys.current_user`, and `computed_fields` (`template`, `format_qty`, `format_date`, `uppercase`, `lowercase`, `truncate`).
4. `test_null_link_and_empty_lookup_yield_empty_string_not_error`: when a `link` field is `None` or a `lookup` matches 0 rows, that alias resolves to `{}` and `{data.bom.custom_field}` formats cleanly as `""`.
5. `test_permission_enforcement_fail_closed_and_ignore_permissions_override`: under a test user lacking `read` permission on the primary DocType or a joined/lookup DocType, `resolve_template_data(..., ignore_permissions=False)` raises `frappe.PermissionError`; with `ignore_permissions=True` it succeeds while still reading `KTA Zebra Templates` via `ignore_permissions=True`.
6. `test_render_template_sanitizes_dynamic_zpl_and_prevents_double_format_on_braces`: a field value `"Part ^1 ~{evil}"` in a `text` `^FH\^FD...^FS` field becomes `"Part \5E1 \7E{evil}"` (never re-formatted as a Python placeholder, `^`/`~` escaped), and in a barcode `^FD...^FS` field becomes `"Part 1 {evil}"` (`^`/`~` stripped).
7. `test_manual_variables_mode_resolves_sample_values`: when `primary_doctype` is blank and `manual_variables` has `[{"name": "item_code", "sample": "KTA-1"}]`, `resolve_context` returns flat `{"item_code": "KTA-1", "sys": {...}, "calc": {...}}`.

- [ ] **Step 2: Run test to verify it fails**

Run: `docker exec -u frappe erpnext-dev-frappe-1 bash -c "cd /home/frappe/frappe-bench && bench --site development.localhost run-tests --app kta_system_utils --module kta_system_utils.kta_zebra_utils.tests.test_data_resolver"`
Expected: FAIL (`ModuleNotFoundError: No module named 'kta_system_utils.kta_zebra_utils.data_resolver'`).

- [ ] **Step 3: Implement `data_resolver.py` and update `printer_manager.py`**

- In `printer_manager.py`:
  - Move `CleanDataWrapper` to module scope (still used by `format_data`), recursively wrapping `dict` values (and Frappe `Document` objects via `getattr`/`get`), returning `""` on `None` or missing keys.
  - Keep `format_data()` strictly zero-DB-query and untouched for `Raw ZPL` runtime values.
  - Add static methods `ZebraPrinterManager.resolve_template_data(...)` and `ZebraPrinterManager.render_template(...)` delegating to `data_resolver`.
- In `data_resolver.py`:
  - `validate_data_sources`: enforce `len(joins) <= 15`, unique non-reserved aliases, topological/DAG cycle check on `source_alias` and filter field references, operator whitelist `{"=", "!=", "like", "in"}`, valid fieldname characters `^[A-Za-z_][A-Za-z0-9_]*$`.
  - Permission checks when `not ignore_permissions`: `frappe.has_permission(primary_doctype, "read", doc=doc, throw=True)` for primary doc and `frappe.has_permission(target_doctype, "read", throw=True)` for every `link`/`lookup` target DocType (child table lookups check parent DocType or `frappe.get_meta(dt).istable` parent permission cleanly, still failing closed if denied).
  - `render_zpl_with_context`: substitute `{data.<path>}` tokens via regex single-pass `re.sub` (which guarantees substituted values containing `{...}` are NEVER double-formatted!), detecting whether the enclosing field uses `^FH\` (apply `escape_zpl_text_value`) or barcode `^BC`/`^BE`/`^B3`/`^BQ`/`^BX` (apply `sanitize_barcode_value`).
  - `get_doctype_schema(doctype)`: check `frappe.has_permission(doctype, "read", throw=True)`, inspect `frappe.get_meta(doctype)`, exclude layout fields (`Section Break`, `Column Break`, `Tab Break`, `HTML`, `Button`), include `name`/`creation`/`modified`/`owner` standard fields, split out `link_fields` (`options`) and `table_fields` (`options`).

- [ ] **Step 4: Run test to verify it passes**

Run: `docker exec -u frappe erpnext-dev-frappe-1 bash -c "cd /home/frappe/frappe-bench && bench --site development.localhost run-tests --app kta_system_utils --module kta_system_utils.kta_zebra_utils.tests.test_data_resolver"`
Expected: PASS (`Ran 7 tests ... OK`).

- [ ] **Step 5: Commit**

```powershell
git add kta_system_utils/kta_zebra_utils/data_resolver.py kta_system_utils/kta_zebra_utils/printer_manager.py kta_system_utils/kta_zebra_utils/tests/test_data_resolver.py
git commit -m "feat(zebra): add recursive CleanDataWrapper and multi-table data resolver"
```

---

### Task 4: Designer Backend Whitelisted APIs (`designer_api.py`)

**Files:**
- Create: `kta_system_utils/kta_zebra_utils/designer_api.py`
- Test: `kta_system_utils/kta_zebra_utils/tests/test_designer_api.py`

**Interfaces:**
- Consumes: `zpl_compiler.compile_layout_to_zpl`, `zpl_compiler.convert_image_bytes_to_gfa`, `data_resolver.validate_data_sources`, `data_resolver.get_doctype_schema`, `data_resolver.resolve_context`, `ZebraPrinterManager`.
- Produces (`@frappe.whitelist()` in `kta_system_utils.kta_zebra_utils.designer_api`, all guarded by `_require_system_manager()`):
  1. `list_designer_resources() -> dict` → `{"templates": list[dict], "printers": list[dict]}`
  2. `get_template_design(template_name: str) -> dict`
  3. `save_template_design(template_name: str, payload: str | dict) -> dict` → `{"name": str, "zebra_template": str, "modified": str}`
  4. `get_doctype_schema(doctype: str) -> dict`
  5. `preview_template_data(data_sources_json: str | dict, docname: str | None = None, row_index: int = 0) -> dict` → `{"context": dict, "row_count": int, "row_index": int}`
  6. `convert_image_to_gfa(image_base64: str, width_mm: float, height_mm: float, dpi: int = 203, threshold: int = 128, dither: int = 0) -> dict`
  7. `test_print_zpl(printer_name: str, zpl_content: str) -> dict` → `{"status": "ok", "printer": str}` (or raises/returns error dict)

- [ ] **Step 1: Write failing tests in `kta_system_utils/kta_zebra_utils/tests/test_designer_api.py`**

Test every endpoint and security gate:
1. `test_non_system_manager_rejected_on_all_designer_endpoints`: switch session user to a non-System-Manager user and assert `frappe.PermissionError` on all endpoints (`list_designer_resources`, `get_template_design`, `save_template_design`, `get_doctype_schema`, `preview_template_data`, `convert_image_to_gfa`, `test_print_zpl`).
2. `test_save_and_get_template_design_roundtrip`: as `Administrator`, call `save_template_design("_Test Designer API", payload)` with visual layout + `data_sources_json`; assert DB record created with `editor_mode == "Visual"`, compiled `zebra_template` returned, and `get_template_design` returns parsed `layout` & `data_sources`.
3. `test_preview_template_data_returns_context_and_row_count`: call `preview_template_data` with `primary_doctype="User"`, `docname="Administrator"`, `child_table={"enabled": True, "source_alias": "doc", "fieldname": "roles", "alias": "row"}`; assert `context["doc"]["name"] == "Administrator"` and `row_count >= 1`.
4. `test_convert_image_to_gfa_accepts_png_and_rejects_oversized_or_corrupt`: verify data-URI PNG returns `gfa_data` + `preview_png_base64`; >2 MB or invalid base64 raises `frappe.ValidationError`.
5. `test_test_print_zpl_checks_printer_permission_and_sends_zpl`: patch `ZebraPrinterManager._user_can_print` and `ZebraPrinter.send`; verify denied printer raises `frappe.PermissionError`, permitted printer calls `send(zpl_content)`.

- [ ] **Step 2: Run test to verify it fails**

Run: `docker exec -u frappe erpnext-dev-frappe-1 bash -c "cd /home/frappe/frappe-bench && bench --site development.localhost run-tests --app kta_system_utils --module kta_system_utils.kta_zebra_utils.tests.test_designer_api"`
Expected: FAIL (`ModuleNotFoundError: No module named 'kta_system_utils.kta_zebra_utils.designer_api'`).

- [ ] **Step 3: Implement `kta_system_utils/kta_zebra_utils/designer_api.py`**

- Enforce `_require_system_manager()` (`if "System Manager" not in frappe.get_roles(frappe.session.user): frappe.throw(..., frappe.PermissionError)`) at the top of every whitelisted function.
- Accept both JSON strings and dicts for `payload` / `data_sources_json` (Frappe RPC sends JSON strings for object args).
- In `save_template_design`: validate `data_sources`, update existing `KTA Zebra Templates` or insert new one with `editor_mode="Visual"`, persist `layout_json`, `data_sources_json`, `primary_doctype`, `label_width_mm`, `label_height_mm`, `dpi`, `print_darkness`, `print_speed`, and rely on `validate()` to compile `zebra_template`.
- In `convert_image_to_gfa`: strip optional `data:image/...;base64,` prefix, decode base64 safely (checking decoded size <= 2 MB), wrap `ValueError` into `frappe.ValidationError`.
- In `test_print_zpl`: verify `printer_name` exists in `KTA Zebra Printers`, check `ZebraPrinterManager._user_can_print(frappe.session.user, printer_name)` (raise `frappe.PermissionError` if False), send via `ZebraPrinterManager().get_printer_instance(printer_name).send(zpl_content)` (respecting `use_mock_zebra_printer` / `in_test`).
- Include `list_designer_resources()` (`System Manager`-gated) returning `templates` (`name`, `editor_mode`, `primary_doctype`) and `printers` (`name`, `ip`, `port`) for the toolbar dropdowns.

- [ ] **Step 4: Run test to verify it passes**

Run: `docker exec -u frappe erpnext-dev-frappe-1 bash -c "cd /home/frappe/frappe-bench && bench --site development.localhost run-tests --app kta_system_utils --module kta_system_utils.kta_zebra_utils.tests.test_designer_api"`
Expected: PASS (`Ran 5 tests ... OK`).

- [ ] **Step 5: Commit**

```powershell
git add kta_system_utils/kta_zebra_utils/designer_api.py kta_system_utils/kta_zebra_utils/tests/test_designer_api.py
git commit -m "feat(zebra): add System Manager designer API endpoints"
```

---

### Task 5: Local JS Dependencies, Pure Preview/History Utils & Reactive Designer State

**Files:**
- Modify: `package.json` (add `"bwip-js": "^4.5.1"` under `dependencies`, run `yarn install`)
- Create: `kta_system_utils/public/zebra-designer/utils/zplPreview.js`
- Create: `kta_system_utils/public/zebra-designer/utils/history.js`
- Create: `kta_system_utils/public/zebra-designer/composables/useDesignerState.js`
- Test: `kta_system_utils/public/zebra-designer/tests/designer_utils.test.mjs`

**Interfaces:**
- Consumes: `designer_api` endpoints (Task 4) via `frappe.call` (in `useDesignerState.js` only; `utils/` are pure ES modules with zero `frappe` dependency so Node tests run directly).
- Produces:
  - `utils/zplPreview.js`:
    - `mmToDots(mm, dpi)`
    - `resolvePlaceholderPath(context, path)` (walks `doc.x`, `bom.y`, flat `item_code`, returns `""` on missing)
    - `interpolateContent(content, context, fallbackToToken = false)` (replaces `{data.<path>}` with resolved value)
    - `compileZplPreview(layout, meta)` (pure JS mirror of `zpl_compiler.py` for instant 0 ms Raw ZPL tab updates)
  - `utils/history.js`:
    - `createHistory(maxSteps = 50)` → `{ push(snapshot), undo(), redo(), canUndo(), canRedo(), clear(initial) }`
  - `composables/useDesignerState.js`:
    - `useDesignerState()` → reactive store with `templateName`, `isNew`, `dirty`, `meta` (`label_width_mm`, `label_height_mm`, `dpi`, `print_darkness`, `print_speed`), `layout` (`{ elements: [] }`), `dataSources`, `selectedId`, `selectedElement`, `previewDocname`, `previewContext`, `previewRowIndex`, `previewRowCount`, `viewMode` (`"split" | "design" | "preview"`), `gridEnabled`, `gridSizeMm`, `snapEnabled`, `zoom`, `templates`, `printers`, `selectedPrinter`, `compiledZpl`, `hasDataSourceJoins`, plus actions `loadTemplate`, `createNewTemplate`, `saveTemplate`, `addElement`, `updateElement`, `deleteSelected`, `duplicateSelected`, `moveLayer`, `nudgeSelected`, `undo`, `redo`, `fetchPreviewData`, `testPrint`.

- [ ] **Step 1: Write failing Node tests in `kta_system_utils/public/zebra-designer/tests/designer_utils.test.mjs`**

```javascript
import test from "node:test";
import assert from "node:assert/strict";
import { mmToDots, resolvePlaceholderPath, interpolateContent, compileZplPreview } from "../utils/zplPreview.js";
import { createHistory } from "../utils/history.js";

test("mmToDots matches Python compiler at 203 and 300 DPI", () => {
  assert.equal(mmToDots(100, 203), 799);
  assert.equal(mmToDots(50, 203), 400);
  assert.equal(mmToDots(100, 300), 1181);
});

test("interpolateContent resolves nested and flat data paths safely", () => {
  const ctx = { doc: { batch_no: "B-42" }, bom: { idx_no: "IND-9" }, item_code: "KTA-1" };
  assert.equal(interpolateContent("LOT: {data.doc.batch_no} / {data.bom.idx_no}", ctx), "LOT: B-42 / IND-9");
  assert.equal(interpolateContent("{data.item_code}-{data.missing.field}", ctx), "KTA-1-");
});

test("compileZplPreview generates valid CI28 ZPL with escaped static braces", () => {
  const zpl = compileZplPreview(
    { elements: [{ id: "1", type: "text", x: 10, y: 5, w: 50, h: 6, content: "Kutu {1}: {data.doc.name}", font: "0", font_height_mm: 4, align: "L", max_lines: 1, rotation: "N" }] },
    { label_width_mm: 100, label_height_mm: 50, dpi: 203 }
  );
  assert.match(zpl, /^\^XA\n\^CI28\n\^PW799\n\^LL400\n/);
  assert.ok(zpl.includes("^FH\\^FDKutu {{1}}: {data.doc.name}^FS"));
  assert.ok(zpl.endsWith("^XZ"));
});

test("createHistory caps at 50 steps and supports undo/redo", () => {
  const h = createHistory(3);
  h.clear({ n: 0 });
  h.push({ n: 1 });
  h.push({ n: 2 });
  h.push({ n: 3 });
  h.push({ n: 4 });
  assert.deepEqual(h.undo(), { n: 3 });
  assert.deepEqual(h.undo(), { n: 2 });
  assert.deepEqual(h.redo(), { n: 3 });
  h.push({ n: 99 });
  assert.equal(h.canRedo(), false);
});
```

- [ ] **Step 2: Run Node test to verify it fails**

Run: `docker exec -u frappe erpnext-dev-frappe-1 bash -c "cd /home/frappe/frappe-bench/apps/kta_system_utils && node --test kta_system_utils/public/zebra-designer/tests/designer_utils.test.mjs"`
Expected: FAIL (`ERR_MODULE_NOT_FOUND`).

- [ ] **Step 3: Add `bwip-js` to `package.json`, install via `yarn`, and implement `zplPreview.js`, `history.js`, and `useDesignerState.js`**

- Add `"dependencies": { "bwip-js": "^4.5.1" }` to `package.json` and run:
  `docker exec -u frappe erpnext-dev-frappe-1 bash -c "cd /home/frappe/frappe-bench/apps/kta_system_utils && yarn install"`
- Implement `zplPreview.js` mirroring the exact ZPL header/escaping/element commands of Task 1.
- Implement `history.js` using deep-cloned snapshots (`structuredClone` / JSON clone) capped at `maxSteps` (50).
- Implement `useDesignerState.js` wiring all Task 4 API calls (`list_designer_resources`, `get_template_design`, `save_template_design`, `preview_template_data`, `convert_image_to_gfa`, `test_print_zpl`) plus `hasDataSourceJoins` computed flag (for the `render_template()` info banner).

- [ ] **Step 4: Run Node test to verify it passes**

Run: `docker exec -u frappe erpnext-dev-frappe-1 bash -c "cd /home/frappe/frappe-bench/apps/kta_system_utils && node --test kta_system_utils/public/zebra-designer/tests/designer_utils.test.mjs"`
Expected: PASS (`pass 4, fail 0`).

- [ ] **Step 5: Commit**

```powershell
git add package.json yarn.lock kta_system_utils/public/zebra-designer/utils/ kta_system_utils/public/zebra-designer/composables/ kta_system_utils/public/zebra-designer/tests/
git commit -m "feat(zebra): add designer preview/history utilities, state composable, and bwip-js"
```

---

### Task 6: Desk Page Shell, Root Layout, Top Toolbar, Left Sidebar & Data Source Panel

**Files:**
- Create: `kta_system_utils/kta_zebra_utils/page/kta_zebra_designer/kta_zebra_designer.json`
- Create: `kta_system_utils/kta_zebra_utils/page/kta_zebra_designer/kta_zebra_designer.py`
- Create: `kta_system_utils/kta_zebra_utils/page/kta_zebra_designer/kta_zebra_designer.js`
- Create: `kta_system_utils/public/zebra-designer/zebra-designer.bundle.js`
- Create: `kta_system_utils/public/zebra-designer/App.vue`
- Create: `kta_system_utils/public/zebra-designer/components/TopToolbar.vue`
- Create: `kta_system_utils/public/zebra-designer/components/LeftSidebar.vue`
- Create: `kta_system_utils/public/zebra-designer/components/DataSourcePanel.vue`

**Interfaces:**
- Consumes: `useDesignerState` (Task 5), `designer_api.get_doctype_schema` (Task 4).
- Produces:
  - Desk route `/app/kta-zebra-designer` (accepting `?template=<name>` query parameter), restricted to `System Manager` role in `kta_zebra_designer.json`.
  - Global entry `window.frappe.ui.setup_zebra_designer_vue($wrapper, initialTemplateName)`.
  - Component event contracts for Task 7 canvases & inspector inside `App.vue` (passing `state` via `provide`/`inject` or explicit props).

- [ ] **Step 1: Create the Frappe Desk Page files (`kta_zebra_designer.json`, `.py`, `.js`)**

- `kta_zebra_designer.json`: `doctype: "Page"`, `module: "kta_zebra_utils"`, `name: "kta_zebra_designer"`, `page_name: "kta_zebra_designer"`, `standard: "Yes"`, `title: "KTA Zebra Designer"`, `roles: [{"role": "System Manager"}]`.
- `kta_zebra_designer.js`: follow `erpnextkta`'s `shopfloor_hub.js` full-width Desk Page pattern (hide `.page-head`, stretch `.layout-main-section` to 100%, read `frappe.utils.get_query_params().template`, `await frappe.require("zebra-designer.bundle.js")`, mount via `frappe.ui.setup_zebra_designer_vue($parent, templateName)` and handle `on_page_show` route param changes + clean unmount).

- [ ] **Step 2: Create `TopToolbar.vue`, `LeftSidebar.vue`, `DataSourcePanel.vue`, `App.vue`, and `zebra-designer.bundle.js`**

- `TopToolbar.vue`: back link to `KTA Zebra Templates` list, template dropdown + **"Yeni Şablon"** modal, `label_width_mm` × `label_height_mm` + `dpi` (`203`/`300`), live preview record selector (when `primary_doctype` set, Frappe search/link input + child-table row pager `◀ 1 / N ▶` when `child_table.enabled`), view mode segmented buttons (`Yan Yana` / `Tasarım` / `Önizleme`), grid/snap toggles & zoom (`50%–300%`), Undo/Redo, printer dropdown + **Test Bas**, **Kaydet**.
- `LeftSidebar.vue`: 2 tabs — **Öğeler** (click or HTML5 drag-start for `text`, `barcode_1d`, `barcode_2d` QR, `barcode_2d` DataMatrix, `line`, `box`, `image`) and **Veri** (renders `DataSourcePanel.vue`).
- `DataSourcePanel.vue`:
  - `primary_doctype` selector (loads schema via `get_doctype_schema`).
  - When `primary_doctype` is set: tree of `doc` fields, configured `joins` (`+ Tablo Bağla` modal supporting both `link` and `lookup` with filter builder), `child_table` toggle & table selector (`row.*`), `computed_fields` (`+ Hesaplanmış Alan` modal: `template`, `format_qty`, `format_date`, `uppercase`, `lowercase`, `truncate`), and `sys` built-in fields. Every field row is draggable (`data-binding="{data.<path>}"`) and has quick-add buttons (`+ Metin`, `+ Barkod`). Shows subtle info banner when joins/doc bindings are used noting `render_template()` compatibility.
  - When `primary_doctype` is empty: **Serbest Değişkenler** (`manual_variables`) editor (name, label, sample preview value) with drag/quick-add emitting `{data.<name>}` for `format_data()` compatibility.
- `App.vue`: 3-column + top-toolbar layout using Frappe Desk CSS variables (`--bg-color`, `--card-bg`, `--border-color`, `--text-color`, `--text-muted`, `--primary`) with placeholder slots ready for Task 7 components.

- [ ] **Step 3: Run `bench migrate` so the new `kta_zebra_designer` Page registers in DB**

Run: `docker exec -u frappe erpnext-dev-frappe-1 bash -c "cd /home/frappe/frappe-bench && bench --site development.localhost migrate"`
Expected: Exit code 0, `kta_zebra_designer` page synced.

- [ ] **Step 4: Commit**

```powershell
git add kta_system_utils/kta_zebra_utils/page/kta_zebra_designer/ kta_system_utils/public/zebra-designer/zebra-designer.bundle.js kta_system_utils/public/zebra-designer/App.vue kta_system_utils/public/zebra-designer/components/TopToolbar.vue kta_system_utils/public/zebra-designer/components/LeftSidebar.vue kta_system_utils/public/zebra-designer/components/DataSourcePanel.vue
git commit -m "feat(zebra): add kta_zebra_designer page shell, toolbar, and data source panel"
```

---

### Task 7: Interactive Design Canvas, Live Preview Canvas & Properties/ZPL Panel

**Files:**
- Create: `kta_system_utils/public/zebra-designer/components/DesignCanvas.vue`
- Create: `kta_system_utils/public/zebra-designer/components/LivePreviewCanvas.vue`
- Create: `kta_system_utils/public/zebra-designer/components/PropertiesPanel.vue`
- Modify: `kta_system_utils/public/zebra-designer/App.vue` (wire all three components + global keyboard shortcuts)

**Interfaces:**
- Consumes: `useDesignerState` (Task 5), `zplPreview.js` (`interpolateContent`, `compileZplPreview`), `jsbarcode` (from Frappe `node_modules`), `bwip-js` (from `kta_system_utils/node_modules`).
- Produces: Complete dual-canvas interactive WYSIWYG editor + live 0 ms preview + element/label inspector + Raw ZPL view.

- [ ] **Step 1: Implement `DesignCanvas.vue`**

- Scaled mm workspace (`pxPerMm = 3.78 * zoom`, adjustable) with top/left mm rulers and optional background grid (`gridSizeMm`, default `1 mm` / `2 mm`).
- Accept HTML5 drop from `LeftSidebar` (new element at drop mm coordinates) and `DataSourcePanel` (new `text` element bound to `{data.<path>}` at drop coordinates).
- Pointer-event drag move with optional snap-to-grid + smart alignment guide lines (horizontal/vertical center & edge snapping against other elements within `0.8 mm` tolerance).
- 8 resize handles (`nw, n, ne, e, se, s, sw, w`) updating `x, y, w, h` in `mm` (pushing a single history snapshot on pointer-up, not every pointermove!).
- Clear visual representation of each element type with placeholder badges (`{data.doc.item_code}`), rotation transform, selection outline, and reverse-print indicator.

- [ ] **Step 2: Implement `LivePreviewCanvas.vue`**

- Renders the exact `label_width_mm × label_height_mm` aspect ratio at the same zoom level with crisp white label stock background & subtle shadow (0 ms reactive update whenever any element, meta, or `previewContext` changes).
- Element renderers:
  - `text`: resolves `interpolateContent(el.content, previewContext)` (showing sample values or placeholder hint if no record selected), respects `font_height_mm`, `align`, `max_lines`, `rotation`, and `reverse` (black fill / white text).
  - `barcode_1d`: renders SVG/Canvas via `JsBarcode` (`CODE128`, `EAN13`, `CODE39`, `displayValue: el.show_text`, safe fallback badge if preview value is empty or invalid EAN13 checksum — never crashes the canvas!).
  - `barcode_2d`: renders `<canvas>` via `bwipjs.toCanvas(canvas, { bcid: el.symbology === "qr" ? "qrcode" : "datamatrix", text: resolvedValue || "SAMPLE", scale: el.magnification, eclevel: el.error_correction })` with try/catch error fallback.
  - `line` / `box`: renders exact mm stroke/fill/border-radius/color/`reverse`.
  - `image`: renders `el.preview_png_base64` (exact Pillow monochrome output) stretched cleanly to `w × h` mm.

- [ ] **Step 3: Implement `PropertiesPanel.vue` and wire `App.vue`**

- `PropertiesPanel.vue` (2 tabs: **Özellikler** and **Ham ZPL**):
  - When an element is selected: `x`, `y`, `w`, `h` (mm), `rotation`, layer buttons (Öne Al / Arkaya Al / Çoğalt / Sil), plus type-specific controls:
    - `text`: content input + quick-insert binding dropdown, font selector (`0` Varsayılan Türkçe Uyumlu, `D`/`E` with firmware Turkish glyph warning tooltip), font height/width mm, alignment, `max_lines`, `reverse`.
    - `barcode_1d`: symbology (`code128`/`ean13`/`code39`), content, `module_width` (1–5), `show_text`.
    - `barcode_2d`: symbology (`qr`/`datamatrix`), content, `magnification` (2–10), `error_correction` (QR only).
    - `line`/`box`: `thickness_mm`, `color` (`B`/`W`), `filled`, `rounding` (0–8), `reverse`.
    - `image`: file picker (PNG/JPG, <= 2 MB), `threshold` slider (0–255), `dither` checkbox, **"Dönüştür / Güncelle"** button calling `convert_image_to_gfa`.
  - When no element is selected: Label Settings (`label_width_mm`, `label_height_mm`, `dpi`, `print_darkness`, `print_speed`).
  - **Ham ZPL** tab: live `compiledZpl` in monospace `<pre>` + **"Kopyala"** button.
- Wire `DesignCanvas`, `LivePreviewCanvas`, and `PropertiesPanel` into `App.vue`, plus keyboard listener (`Ctrl+Z`/`Ctrl+Y` undo/redo, `Ctrl+C`/`Ctrl+V` copy/paste, `Delete`/`Backspace` remove, Arrow keys nudge `0.5 mm` / `Shift+Arrow` `2 mm`, ignored when focus is inside `<input>`/`<textarea>`/`<select>`).

- [ ] **Step 4: Build Vue 3 bundle via Frappe `esbuild` and verify zero build errors**

Run: `docker exec -u frappe erpnext-dev-frappe-1 bash -c "cd /home/frappe/frappe-bench && bench build --app kta_system_utils"`
Expected: Exit code 0, `zebra-designer.bundle.<hash>.js` built cleanly in `sites/assets/kta_system_utils/dist/js/`.

- [ ] **Step 5: Commit**

```powershell
git add kta_system_utils/public/zebra-designer/
git commit -m "feat(zebra): implement dual design/preview canvases and properties inspector"
```

---

### Task 8: Full Verification & End-to-End Smoke Test

**Files:**
- Verify only (fix any issues found during verification before final commit).

- [ ] **Step 1: Run complete Python test suite for all new and modified zebra modules**

Run:
```powershell
docker exec -u frappe erpnext-dev-frappe-1 bash -c "cd /home/frappe/frappe-bench && bench --site development.localhost run-tests --app kta_system_utils --module kta_system_utils.kta_zebra_utils.tests.test_zpl_compiler && bench --site development.localhost run-tests --app kta_system_utils --module kta_system_utils.kta_zebra_utils.tests.test_data_resolver && bench --site development.localhost run-tests --app kta_system_utils --module kta_system_utils.kta_zebra_utils.tests.test_designer_api && bench --site development.localhost run-tests --app kta_system_utils --module kta_system_utils.kta_zebra_utils.doctype.kta_zebra_templates.test_kta_zebra_templates"
```
Expected: All test modules PASS with 0 failures and 0 errors.

- [ ] **Step 2: Run Node unit tests and production asset build**

Run:
```powershell
docker exec -u frappe erpnext-dev-frappe-1 bash -c "cd /home/frappe/frappe-bench/apps/kta_system_utils && node --test kta_system_utils/public/zebra-designer/tests/*.test.mjs"
docker exec -u frappe erpnext-dev-frappe-1 bash -c "cd /home/frappe/frappe-bench && bench build --app kta_system_utils"
```
Expected: All Node tests PASS and `bench build --app kta_system_utils` succeeds with 0 errors.

- [ ] **Step 3: Verify existing `Raw ZPL` backward compatibility & `ruff` lint**

Run:
```powershell
docker exec -u frappe erpnext-dev-frappe-1 bash -c "cd /home/frappe/frappe-bench/apps/kta_system_utils && ruff check kta_system_utils/kta_zebra_utils/zpl_compiler.py kta_system_utils/kta_zebra_utils/data_resolver.py kta_system_utils/kta_zebra_utils/designer_api.py kta_system_utils/kta_zebra_utils/printer_manager.py kta_system_utils/kta_zebra_utils/doctype/kta_zebra_templates/kta_zebra_templates.py"
```
Expected: Exit code 0 (or clean up any lint warnings and commit fixes).

- [ ] **Step 4: Verify clean git status and Conventional Commit history**

Run: `git status; git log -n 10 --oneline`
Expected: Clean working tree, all commits follow Conventional Commits (`feat(zebra): ...`, `docs(zebra): ...`).
