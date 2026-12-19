import { computed, ref } from "vue";
import { createHistory } from "../utils/history.js";
import { compileZplPreview } from "../utils/zplPreview.js";

const API_BASE = "kta_system_utils.kta_zebra_utils.designer_api";

function defaultMeta(overrides = {}) {
  return {
    label_width_mm: Number(overrides.label_width_mm ?? 100) || 100,
    label_height_mm: Number(overrides.label_height_mm ?? 50) || 50,
    dpi: Number(overrides.dpi ?? 203) || 203,
    print_darkness: overrides.print_darkness ?? null,
    print_speed: overrides.print_speed ?? null,
  };
}

function defaultDataSources(primaryDoctype = "") {
  return {
    primary_doctype: primaryDoctype || "",
    joins: [],
    child_table: { enabled: false },
    computed_fields: [],
    manual_variables: [],
  };
}

function normalizeDataSources(raw, fallbackPrimary = "") {
  const ds = raw && typeof raw === "object" ? raw : {};
  return {
    primary_doctype: String(ds.primary_doctype || fallbackPrimary || ""),
    joins: Array.isArray(ds.joins) ? JSON.parse(JSON.stringify(ds.joins)) : [],
    child_table:
      ds.child_table && typeof ds.child_table === "object"
        ? JSON.parse(JSON.stringify(ds.child_table))
        : { enabled: false },
    computed_fields: Array.isArray(ds.computed_fields)
      ? JSON.parse(JSON.stringify(ds.computed_fields))
      : [],
    manual_variables: Array.isArray(ds.manual_variables)
      ? JSON.parse(JSON.stringify(ds.manual_variables))
      : [],
  };
}

function normalizeLayout(raw) {
  const elements = Array.isArray(raw?.elements) ? JSON.parse(JSON.stringify(raw.elements)) : [];
  return { elements };
}

function createElementId() {
  if (typeof globalThis.crypto?.randomUUID === "function") {
    return globalThis.crypto.randomUUID();
  }
  return `el_${Date.now().toString(36)}_${Math.random().toString(36).slice(2, 8)}`;
}

function roundMm(value) {
  return Math.round(Number(value || 0) * 100) / 100;
}

function buildDefaultElement(type, overrides = {}) {
  const base = {
    id: overrides.id || createElementId(),
    type,
    x: roundMm(overrides.x ?? 5),
    y: roundMm(overrides.y ?? 5),
    rotation: overrides.rotation || "N",
  };

  if (type === "text") {
    return {
      ...base,
      w: roundMm(overrides.w ?? 40),
      h: roundMm(overrides.h ?? 6),
      content: overrides.content ?? "Metin",
      font: overrides.font ?? "0",
      font_height_mm: Number(overrides.font_height_mm ?? 4),
      font_width_mm: overrides.font_width_mm ?? null,
      align: overrides.align ?? "L",
      valign: overrides.valign ?? "T",
      max_lines: Number(overrides.max_lines ?? 1),
      reverse: Boolean(overrides.reverse ?? false),
    };
  }

  if (type === "barcode_1d") {
    return {
      ...base,
      w: roundMm(overrides.w ?? 40),
      h: roundMm(overrides.h ?? 12),
      symbology: overrides.symbology ?? "code128",
      content: overrides.content ?? "12345678",
      module_width: Number(overrides.module_width ?? 2),
      show_text: overrides.show_text ?? true,
    };
  }

  if (type === "barcode_2d") {
    return {
      ...base,
      w: roundMm(overrides.w ?? 18),
      h: roundMm(overrides.h ?? 18),
      symbology: overrides.symbology ?? "qr",
      content: overrides.content ?? "SAMPLE",
      magnification: Number(overrides.magnification ?? 4),
      error_correction: overrides.error_correction ?? "M",
    };
  }

  if (type === "line") {
    return {
      ...base,
      w: roundMm(overrides.w ?? 30),
      h: roundMm(overrides.h ?? 0.5),
      thickness_mm: Number(overrides.thickness_mm ?? 0.5),
      color: overrides.color ?? "B",
      filled: overrides.filled ?? true,
      rounding: Number(overrides.rounding ?? 0),
      reverse: Boolean(overrides.reverse ?? false),
    };
  }

  if (type === "box") {
    return {
      ...base,
      w: roundMm(overrides.w ?? 30),
      h: roundMm(overrides.h ?? 15),
      thickness_mm: Number(overrides.thickness_mm ?? 0.4),
      color: overrides.color ?? "B",
      filled: Boolean(overrides.filled ?? false),
      rounding: Number(overrides.rounding ?? 0),
      reverse: Boolean(overrides.reverse ?? false),
    };
  }

  if (type === "image") {
    return {
      ...base,
      w: roundMm(overrides.w ?? 20),
      h: roundMm(overrides.h ?? 20),
      gfa_data: overrides.gfa_data ?? "",
      total_bytes: Number(overrides.total_bytes ?? 0),
      bytes_per_row: Number(overrides.bytes_per_row ?? 0),
      preview_png_base64: overrides.preview_png_base64 ?? "",
      threshold: Number(overrides.threshold ?? 128),
      dither: Boolean(overrides.dither ?? false),
    };
  }

  return {
    ...base,
    w: roundMm(overrides.w ?? 20),
    h: roundMm(overrides.h ?? 10),
    ...overrides,
  };
}

async function callApi(methodName, args = {}) {
  if (typeof globalThis.frappe?.call !== "function") {
    throw new Error("frappe.call is not available.");
  }
  const response = await globalThis.frappe.call({
    method: `${API_BASE}.${methodName}`,
    args,
  });
  return response?.message;
}

/**
 * Reactive state store and action layer for the KTA Zebra Visual Template Designer.
 */
export function useDesignerState() {
  const templateName = ref("");
  const isNew = ref(true);
  const dirty = ref(false);
  const meta = ref(defaultMeta());
  const layout = ref({ elements: [] });
  const dataSources = ref(defaultDataSources());
  const selectedId = ref(null);

  const previewDocname = ref("");
  const previewContext = ref({});
  const previewRowIndex = ref(0);
  const previewRowCount = ref(1);
  let previewRequestSeq = 0;

  const viewMode = ref("split");
  const gridEnabled = ref(true);
  const gridSizeMm = ref(2);
  const snapEnabled = ref(true);
  const zoom = ref(1);

  const templates = ref([]);
  const printers = ref([]);
  const selectedPrinter = ref("");

  const loading = ref(false);
  const saving = ref(false);
  const printing = ref(false);

  const history = createHistory(50);
  const historyTick = ref(0);

  function snapshotState() {
    return {
      layout: layout.value,
      meta: meta.value,
    };
  }

  function pushHistory() {
    history.push(snapshotState());
    historyTick.value += 1;
  }

  function resetHistory() {
    history.clear(snapshotState());
    historyTick.value += 1;
  }

  resetHistory();

  const selectedElement = computed(() => {
    if (!selectedId.value) {
      return null;
    }
    return layout.value.elements.find((el) => el.id === selectedId.value) || null;
  });

  const canUndo = computed(() => {
    void historyTick.value;
    return history.canUndo();
  });

  const canRedo = computed(() => {
    void historyTick.value;
    return history.canRedo();
  });

  const compiledZpl = computed(() => {
    try {
      return compileZplPreview(layout.value, meta.value);
    } catch {
      return "";
    }
  });

  const hasDataSourceJoins = computed(() => {
    const ds = dataSources.value || {};
    return Boolean(
      ds.primary_doctype ||
        (Array.isArray(ds.joins) && ds.joins.length > 0) ||
        ds.child_table?.enabled ||
        (Array.isArray(ds.computed_fields) && ds.computed_fields.length > 0)
    );
  });

  async function loadResources() {
    const res = await callApi("list_designer_resources");
    templates.value = Array.isArray(res?.templates) ? res.templates : [];
    printers.value = Array.isArray(res?.printers) ? res.printers : [];
    if (!selectedPrinter.value && printers.value.length > 0) {
      selectedPrinter.value = printers.value[0].name;
    }
    return res;
  }

  async function loadTemplate(name) {
    if (!name) {
      return null;
    }
    loading.value = true;
    try {
      const res = await callApi("get_template_design", { template_name: name });
      templateName.value = res.name;
      isNew.value = false;
      meta.value = defaultMeta({
        label_width_mm: res.label_width_mm,
        label_height_mm: res.label_height_mm,
        dpi: res.dpi,
        print_darkness: res.print_darkness,
        print_speed: res.print_speed,
      });
      layout.value = normalizeLayout(res.layout);
      dataSources.value = normalizeDataSources(res.data_sources, res.primary_doctype);
      selectedId.value = null;
      previewRequestSeq += 1;
      previewDocname.value = "";
      const sampleCtx = {};
      if (!dataSources.value.primary_doctype && Array.isArray(dataSources.value.manual_variables)) {
        for (const item of dataSources.value.manual_variables) {
          if (item && item.name) {
            sampleCtx[item.name] = item.sample ?? "";
          }
        }
      }
      previewContext.value = sampleCtx;
      previewRowIndex.value = 0;
      previewRowCount.value = 1;
      dirty.value = Boolean(res.imported_from_raw);
      resetHistory();
      if (res.imported_from_raw && typeof window !== "undefined" && window.frappe?.show_alert) {
        window.frappe.show_alert({
          message: "Ham ZPL şablonu görsel öğelere dönüştürüldü. İnce ayar yapıp kaydedebilirsiniz.",
          indicator: "blue",
        });
      }
      return res;
    } finally {
      loading.value = false;
    }
  }

  function createNewTemplate(name, options = {}) {
    templateName.value = String(name || "").trim();
    isNew.value = true;
    meta.value = defaultMeta(options);
    layout.value = { elements: [] };
    dataSources.value = defaultDataSources(options.primary_doctype || "");
    selectedId.value = null;
    previewRequestSeq += 1;
    previewDocname.value = "";
    previewContext.value = {};
    previewRowIndex.value = 0;
    previewRowCount.value = 1;
    dirty.value = true;
    resetHistory();
  }

  async function saveTemplate(nameOverride) {
    const targetName = String(nameOverride || templateName.value || "").trim();
    if (!targetName) {
      throw new Error("Template name is required.");
    }
    saving.value = true;
    try {
      const payload = {
        primary_doctype: dataSources.value.primary_doctype || "",
        label_width_mm: meta.value.label_width_mm,
        label_height_mm: meta.value.label_height_mm,
        dpi: meta.value.dpi,
        print_darkness: meta.value.print_darkness,
        print_speed: meta.value.print_speed,
        layout: layout.value,
        data_sources: dataSources.value,
      };
      const res = await callApi("save_template_design", {
        template_name: targetName,
        payload: JSON.stringify(payload),
      });
      templateName.value = res?.name || targetName;
      isNew.value = false;
      dirty.value = false;
      await loadResources().catch(() => {});
      return res;
    } finally {
      saving.value = false;
    }
  }

  function addElement(elementOrType, overrides = {}) {
    const type = typeof elementOrType === "string" ? elementOrType : elementOrType?.type || "text";
    const mergedOverrides =
      typeof elementOrType === "object" && elementOrType !== null
        ? { ...elementOrType, ...overrides }
        : overrides;
    const element = buildDefaultElement(type, mergedOverrides);
    layout.value = {
      ...layout.value,
      elements: [...layout.value.elements, element],
    };
    selectedId.value = element.id;
    dirty.value = true;
    pushHistory();
    return element;
  }

  function updateElement(id, patch, options = {}) {
    const targetId = id || selectedId.value;
    if (!targetId || !patch || typeof patch !== "object") {
      return;
    }
    const idx = layout.value.elements.findIndex((el) => el.id === targetId);
    if (idx === -1) {
      return;
    }
    const updated = { ...layout.value.elements[idx], ...patch };
    const nextElements = [...layout.value.elements];
    nextElements[idx] = updated;
    layout.value = { ...layout.value, elements: nextElements };
    dirty.value = true;
    if (options.recordHistory !== false) {
      pushHistory();
    }
  }

  function deleteSelected() {
    if (!selectedId.value) {
      return;
    }
    const nextElements = layout.value.elements.filter((el) => el.id !== selectedId.value);
    if (nextElements.length === layout.value.elements.length) {
      return;
    }
    layout.value = { ...layout.value, elements: nextElements };
    selectedId.value = null;
    dirty.value = true;
    pushHistory();
  }

  function duplicateSelected() {
    const current = selectedElement.value;
    if (!current) {
      return null;
    }
    const copy = {
      ...JSON.parse(JSON.stringify(current)),
      id: createElementId(),
      x: roundMm((current.x ?? 0) + 2),
      y: roundMm((current.y ?? 0) + 2),
    };
    layout.value = {
      ...layout.value,
      elements: [...layout.value.elements, copy],
    };
    selectedId.value = copy.id;
    dirty.value = true;
    pushHistory();
    return copy;
  }

  function moveLayer(direction) {
    if (!selectedId.value) {
      return;
    }
    const elements = [...layout.value.elements];
    const idx = elements.findIndex((el) => el.id === selectedId.value);
    if (idx === -1) {
      return;
    }

    let newIdx = idx;
    if (direction === "up" && idx < elements.length - 1) {
      newIdx = idx + 1;
    } else if (direction === "down" && idx > 0) {
      newIdx = idx - 1;
    } else if (direction === "top" && idx < elements.length - 1) {
      newIdx = elements.length - 1;
    } else if (direction === "bottom" && idx > 0) {
      newIdx = 0;
    } else {
      return;
    }

    const [item] = elements.splice(idx, 1);
    elements.splice(newIdx, 0, item);
    layout.value = { ...layout.value, elements };
    dirty.value = true;
    pushHistory();
  }

  function nudgeSelected(dxMm = 0, dyMm = 0) {
    const current = selectedElement.value;
    if (!current) {
      return;
    }
    updateElement(current.id, {
      x: roundMm((current.x ?? 0) + dxMm),
      y: roundMm((current.y ?? 0) + dyMm),
    });
  }

  function applyHistorySnapshot(snapshot) {
    if (!snapshot) {
      return;
    }
    layout.value = normalizeLayout(snapshot.layout);
    if (snapshot.meta) {
      meta.value = defaultMeta(snapshot.meta);
    }
    if (selectedId.value && !layout.value.elements.some((el) => el.id === selectedId.value)) {
      selectedId.value = null;
    }
    dirty.value = true;
    historyTick.value += 1;
  }

  function undo() {
    const prev = history.undo();
    if (prev) {
      applyHistorySnapshot(prev);
    }
  }

  function redo() {
    const next = history.redo();
    if (next) {
      applyHistorySnapshot(next);
    }
  }

  async function fetchPreviewData(docnameOverride, rowIndexOverride) {
    const requestSeq = ++previewRequestSeq;
    const targetDocname =
      docnameOverride !== undefined ? docnameOverride : previewDocname.value || null;
    const targetRow =
      rowIndexOverride !== undefined ? rowIndexOverride : previewRowIndex.value || 0;

    const res = await callApi("preview_template_data", {
      data_sources_json: JSON.stringify(dataSources.value),
      docname: targetDocname || null,
      row_index: targetRow,
    });
    if (requestSeq !== previewRequestSeq) {
      return null;
    }
    if (docnameOverride !== undefined) {
      previewDocname.value = docnameOverride || "";
    }
    previewContext.value = res?.context || {};
    previewRowCount.value = res?.row_count ?? 1;
    previewRowIndex.value = res?.row_index ?? 0;
    return res;
  }

  async function convertImageToGfa({
    image_base64,
    width_mm,
    height_mm,
    dpi,
    threshold = 128,
    dither = false,
  }) {
    return callApi("convert_image_to_gfa", {
      image_base64,
      width_mm,
      height_mm,
      dpi: dpi ?? meta.value.dpi,
      threshold,
      dither: dither ? 1 : 0,
    });
  }

  async function testPrint(printerNameOverride, zplOverride) {
    const printerName = printerNameOverride || selectedPrinter.value;
    const zplContent = zplOverride || compiledZpl.value;
    printing.value = true;
    try {
      return await callApi("test_print_zpl", {
        printer_name: printerName,
        zpl_content: zplContent,
      });
    } finally {
      printing.value = false;
    }
  }

  return {
    templateName,
    isNew,
    dirty,
    meta,
    layout,
    dataSources,
    selectedId,
    selectedElement,
    previewDocname,
    previewContext,
    previewRowIndex,
    previewRowCount,
    viewMode,
    gridEnabled,
    gridSizeMm,
    snapEnabled,
    zoom,
    templates,
    printers,
    selectedPrinter,
    compiledZpl,
    hasDataSourceJoins,
    canUndo,
    canRedo,
    loading,
    saving,
    printing,
    loadResources,
    loadTemplate,
    createNewTemplate,
    saveTemplate,
    addElement,
    updateElement,
    deleteSelected,
    duplicateSelected,
    moveLayer,
    nudgeSelected,
    pushHistory,
    undo,
    redo,
    fetchPreviewData,
    convertImageToGfa,
    testPrint,
  };
}
