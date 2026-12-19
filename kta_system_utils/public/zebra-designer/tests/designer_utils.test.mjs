import test from "node:test";
import assert from "node:assert/strict";
import {
  mmToDots,
  resolvePlaceholderPath,
  interpolateContent,
  compileZplPreview,
} from "../utils/zplPreview.js";
import { createHistory } from "../utils/history.js";

test("mmToDots matches Python compiler at 203 and 300 DPI", () => {
  assert.equal(mmToDots(100, 203), 799);
  assert.equal(mmToDots(50, 203), 400);
  assert.equal(mmToDots(100, 300), 1181);
});

test("interpolateContent resolves nested and flat data paths safely", () => {
  const ctx = {
    doc: { batch_no: "B-42" },
    bom: { idx_no: "IND-9" },
    item_code: "KTA-1",
  };
  assert.equal(
    interpolateContent("LOT: {data.doc.batch_no} / {data.bom.idx_no}", ctx),
    "LOT: B-42 / IND-9"
  );
  assert.equal(interpolateContent("{data.item_code}-{data.missing.field}", ctx), "KTA-1-");
  assert.equal(
    interpolateContent("{data.item_code}-{data.missing.field}", ctx, true),
    "KTA-1-{data.missing.field}"
  );
  assert.equal(resolvePlaceholderPath(ctx, "doc.batch_no"), "B-42");
  assert.equal(resolvePlaceholderPath(ctx, "missing.path"), "");
});

test("compileZplPreview generates valid CI28 ZPL with escaped static braces", () => {
  const zpl = compileZplPreview(
    {
      elements: [
        {
          id: "1",
          type: "text",
          x: 10,
          y: 5,
          w: 50,
          h: 6,
          content: "Kutu {1}: {data.doc.name}",
          font: "0",
          font_height_mm: 4,
          align: "L",
          max_lines: 1,
          rotation: "N",
        },
      ],
    },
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

test("compileZplPreview compiles all element types and optional printer settings", () => {
  const zpl = compileZplPreview(
    {
      elements: [
        {
          id: "t1",
          type: "text",
          x: 5,
          y: 5,
          w: 40,
          h: 8,
          content: "A\\B^C~D\nE",
          font: "0",
          font_height_mm: 4,
          font_width_mm: 3,
          align: "C",
          max_lines: 2,
          rotation: "N",
          reverse: true,
        },
        {
          id: "b1",
          type: "barcode_1d",
          symbology: "code128",
          x: 5,
          y: 15,
          w: 40,
          h: 10,
          content: "SN^{data.doc.name}~\n",
          module_width: 2,
          show_text: true,
          rotation: "N",
        },
        {
          id: "b2",
          type: "barcode_2d",
          symbology: "qr",
          x: 50,
          y: 10,
          w: 20,
          h: 20,
          content: "{data.doc.name}",
          magnification: 4,
          error_correction: "H",
          rotation: "N",
        },
        {
          id: "s1",
          type: "box",
          x: 2,
          y: 2,
          w: 20,
          h: 10,
          thickness_mm: 0.5,
          color: "B",
          filled: false,
          rounding: 2,
          reverse: false,
        },
        {
          id: "i1",
          type: "image",
          x: 60,
          y: 30,
          w: 10,
          h: 10,
          total_bytes: 16,
          bytes_per_row: 2,
          gfa_data: "FF",
        },
      ],
    },
    {
      label_width_mm: 100,
      label_height_mm: 50,
      dpi: 203,
      print_darkness: 15,
      print_speed: 4,
    }
  );
  assert.ok(zpl.includes("\n^MD15\n^PR4\n"));
  assert.ok(
    zpl.includes(
      "^FO40,40^GB320,64,64,B,0^FS\n^FO40,40^FR^A0N,32,24^FB320,2,0,C,0^FH\\^FDA\\5CB\\5EC\\7ED\\&E^FS"
    )
  );
  assert.ok(zpl.includes("^BY2^BCN,80,Y,N,N^FDSN{data.doc.name}^FS"));
  assert.ok(zpl.includes("^BQN,2,4^FDHA,{data.doc.name}^FS"));
  assert.ok(zpl.includes("^GB160,80,4,B,2^FS"));
  assert.ok(zpl.includes("^GFA,16,16,2,FF^FS"));
});

test("compileZplPreview rotates lines around center and wraps reverse text with solid black GB", () => {
  const zpl = compileZplPreview(
    {
      elements: [
        {
          id: "rev_n",
          type: "text",
          x: 2,
          y: 1,
          w: 10.01,
          h: 5,
          content: "KTA",
          font: "0",
          font_height_mm: 4.88,
          font_width_mm: 5.76,
          align: "L",
          max_lines: 1,
          rotation: "N",
          reverse: true,
        },
        {
          id: "rev_r",
          type: "text",
          x: 10,
          y: 10,
          w: 20,
          h: 6,
          content: "SIDE",
          font: "0",
          font_height_mm: 4,
          align: "L",
          max_lines: 1,
          rotation: "R",
          reverse: true,
        },
        {
          id: "rev_zero_h",
          type: "text",
          x: 5,
          y: 20,
          w: 15,
          h: 0,
          content: "AUTO",
          font: "0",
          font_height_mm: 4,
          align: "L",
          max_lines: 1,
          rotation: "N",
          reverse: true,
        },
        {
          id: "line_r",
          type: "line",
          x: 58.06,
          y: 31.03,
          w: 11.01,
          h: 0.5,
          rotation: "R",
          thickness_mm: 0.5,
          color: "B",
        },
        {
          id: "box_r",
          type: "box",
          x: 10,
          y: 20,
          w: 20,
          h: 10,
          rotation: "R",
          thickness_mm: 0.5,
          color: "B",
          filled: false,
          rounding: 1,
        },
      ],
    },
    { label_width_mm: 100, label_height_mm: 60, dpi: 203 }
  );

  assert.ok(
    zpl.includes("^FO16,8^GB80,40,40,B,0^FS\n^FO16,8^FR^A0N,39,46^FB80,1,0,L,0^FH\\^FDKTA^FS")
  );
  const wR = mmToDots(20, 203);
  const hR = mmToDots(6, 203);
  const fhR = mmToDots(4, 203);
  const txR = 80 + Math.max(0, hR - fhR);
  assert.ok(zpl.includes(`^FO80,80^GB${hR},${wR},${Math.min(hR, wR)},B,0^FS\n^FO${txR},80^FR^A0R,`));
  const fhAuto = mmToDots(4, 203);
  const expectedH = Math.max(1, Math.round(fhAuto * 1 * 1.15));
  const wAuto = mmToDots(15, 203);
  assert.ok(
    zpl.includes(
      `^FO40,160^GB${wAuto},${expectedH},${Math.min(wAuto, expectedH)},B,0^FS\n^FO40,160^FR^A0N,`
    )
  );
  assert.ok(zpl.includes("^FO506,206^GB4,88,4,B,0^FS"));
  assert.ok(
    zpl.includes(
      `^FO${mmToDots(15, 203)},${mmToDots(15, 203)}^GB${mmToDots(10, 203)},${mmToDots(20, 203)},${mmToDots(0.5, 203)},B,1^FS`
    )
  );
});

test("compileZplPreview shifts text origin for valign M and B while keeping GB anchored", () => {
  const base = {
    type: "text",
    x: 72.5,
    y: 1,
    w: 25.3,
    h: 5,
    content: "2026-12-18",
    font: "0",
    font_height_mm: 3.25,
    font_width_mm: 2.75,
    align: "C",
    max_lines: 1,
    rotation: "N",
    reverse: true,
  };
  const zplMid = compileZplPreview(
    { elements: [{ ...base, id: "m", valign: "M" }] },
    { label_width_mm: 100, label_height_mm: 60, dpi: 203 }
  );
  const zplBot = compileZplPreview(
    { elements: [{ ...base, id: "b", valign: "B" }] },
    { label_width_mm: 100, label_height_mm: 60, dpi: 203 }
  );
  assert.ok(
    zplMid.includes(
      "^FO579,8^GB202,40,40,B,0^FS\n^FO579,15^FR^A0N,26,22^FB202,1,0,C,0^FH\\^FD2026-12-18^FS"
    )
  );
  assert.ok(
    zplBot.includes(
      "^FO579,8^GB202,40,40,B,0^FS\n^FO579,22^FR^A0N,26,22^FB202,1,0,C,0^FH\\^FD2026-12-18^FS"
    )
  );
});
