<script setup>
import { computed, nextTick, onMounted, reactive, watch } from "vue";
import JsBarcode from "jsbarcode";
import bwipjs from "bwip-js/browser";
import { interpolateContent } from "../utils/zplPreview.js";

const props = defineProps({
	state: {
		type: Object,
		required: true,
	},
});

const PX_PER_MM_BASE = 3.78;
const DATA_TOKEN_TEST_RE = /\{data\.[A-Za-z_][A-Za-z0-9_.]*\}/;
const ROTATION_DEGREES = {
	N: 0,
	R: 90,
	I: 180,
	B: 270,
};
const JSBARCODE_FORMATS = {
	code128: "CODE128",
	ean13: "EAN13",
	code39: "CODE39",
};

const svgRefs = new Map();
const canvasRefs = new Map();
const barcodeErrors = reactive({});
const barcodePlaceholders = reactive({});

const zoom = computed(() => Number(props.state.zoom.value || 1));
const labelWidthMm = computed(() => Math.max(5, Number(props.state.meta.value?.label_width_mm || 100)));
const labelHeightMm = computed(() => Math.max(5, Number(props.state.meta.value?.label_height_mm || 50)));
const baseWidthPx = computed(() => labelWidthMm.value * PX_PER_MM_BASE);
const baseHeightPx = computed(() => labelHeightMm.value * PX_PER_MM_BASE);
const scaledWidthPx = computed(() => baseWidthPx.value * zoom.value);
const scaledHeightPx = computed(() => baseHeightPx.value * zoom.value);
const elements = computed(() => props.state.layout.value?.elements || []);
const primaryDoctype = computed(() => props.state.dataSources.value?.primary_doctype || "");
const previewDocname = computed(() => props.state.previewDocname.value || "");
const hasLiveContext = computed(
	() => Object.keys(props.state.previewContext.value || {}).length > 0
);
const isPlaceholderMode = computed(
	() => Boolean(primaryDoctype.value) && !previewDocname.value && !hasLiveContext.value
);

const effectiveContext = computed(() => {
	const now = new Date();
	const dd = String(now.getDate()).padStart(2, "0");
	const mm = String(now.getMonth() + 1).padStart(2, "0");
	const yyyy = now.getFullYear();
	const hh = String(now.getHours()).padStart(2, "0");
	const min = String(now.getMinutes()).padStart(2, "0");

	const baseSys = {
		print_date: `${dd}.${mm}.${yyyy}`,
		print_date_iso: `${yyyy}-${mm}-${dd}`,
		print_time: `${hh}:${min}`,
		current_user: window.frappe?.session?.user || "kullanici",
		current_user_fullname: window.frappe?.session?.user_fullname || "Örnek Kullanıcı",
	};

	const merged = {};
	if (!primaryDoctype.value) {
		const manualVars = props.state.dataSources.value?.manual_variables || [];
		for (const v of manualVars) {
			if (v?.name) {
				merged[v.name] = v.sample ?? "";
			}
		}
	}

	const live = props.state.previewContext.value || {};
	for (const [key, val] of Object.entries(live)) {
		merged[key] = val;
	}
	merged.sys =
		live.sys && typeof live.sys === "object" ? { ...baseSys, ...live.sys } : baseSys;

	return merged;
});

function setSvgRef(id, el) {
	if (el) {
		svgRefs.set(id, el);
	} else {
		svgRefs.delete(id);
	}
}

function setCanvasRef(id, el) {
	if (el) {
		canvasRefs.set(id, el);
	} else {
		canvasRefs.delete(id);
	}
}

function resolveValue(content) {
	return interpolateContent(content ?? "", effectiveContext.value, true);
}

function getRotationDeg(rotation) {
	return ROTATION_DEGREES[String(rotation || "N").toUpperCase()] ?? 0;
}

function getElementFrameStyle(el, idx) {
	const deg = getRotationDeg(el.rotation);
	const style = {
		left: `${Number(el.x || 0) * PX_PER_MM_BASE}px`,
		top: `${Number(el.y || 0) * PX_PER_MM_BASE}px`,
		width: `${Math.max(1, Number(el.w || 0) * PX_PER_MM_BASE)}px`,
		height: `${Math.max(1, Number(el.h || 0) * PX_PER_MM_BASE)}px`,
		zIndex: idx + 1,
		transform: deg ? `rotate(${deg}deg)` : "none",
		transformOrigin: "center center",
	};
	if ((el.type === "line" || el.type === "box") && el.reverse) {
		style.mixBlendMode = "difference";
	}
	return style;
}

function getTextContainerStyle(el) {
	const valignMap = { T: "flex-start", M: "center", B: "flex-end" };
	const valign = String(el.valign || "T").toUpperCase();
	return {
		display: "flex",
		flexDirection: "column",
		justifyContent: valignMap[valign] || "flex-start",
		width: "100%",
		height: "100%",
		overflow: "hidden",
		backgroundColor: el.reverse ? "#000000" : "transparent",
	};
}

function getTextStyle(el) {
	const fhMm = Math.max(1, Number(el.font_height_mm || 4));
	const fontSizePx = Math.max(4, fhMm * PX_PER_MM_BASE);
	const alignMap = { L: "left", C: "center", R: "right" };
	const maxLines = Math.max(1, parseInt(el.max_lines ?? 1, 10) || 1);
	const style = {
		width: "100%",
		fontSize: `${fontSizePx}px`,
		lineHeight: "1.08",
		textAlign: alignMap[String(el.align || "L").toUpperCase()] || "left",
		fontFamily:
			el.font === "D" || el.font === "E"
				? '"Courier New", ui-monospace, monospace'
				: '"Arial", "Helvetica Neue", Helvetica, sans-serif',
		color: el.reverse ? "#ffffff" : "#000000",
	};
	if (maxLines === 1) {
		style.display = "block";
		style.whiteSpace = "nowrap";
		style.textOverflow = "ellipsis";
	} else {
		style.display = "-webkit-box";
		style.whiteSpace = "pre-wrap";
		style.WebkitLineClamp = String(maxLines);
	}

	const fwMm = el.font_width_mm;
	if (fwMm !== null && fwMm !== undefined && fwMm !== "" && Number(fwMm) > 0) {
		const ratio = Number(fwMm) / fhMm;
		const clamped = Math.max(0.35, Math.min(3, ratio));
		if (Math.abs(clamped - 1) > 0.05) {
			style.transform = `scaleX(${clamped.toFixed(3)})`;
			style.transformOrigin =
				el.align === "C" ? "center center" : el.align === "R" ? "right center" : "left center";
		}
	}
	return style;
}

function getShapeStyle(el) {
	const isFilled = Boolean(el.filled) || el.type === "line";
	const isWhite = String(el.color || "B").toUpperCase() === "W";
	const wPx = Math.max(1, Number(el.w || 0) * PX_PER_MM_BASE);
	const hPx = Math.max(1, Number(el.h || 0) * PX_PER_MM_BASE);
	const rounding = Math.max(0, Math.min(8, Number(el.rounding || 0)));
	const radiusPx = (rounding / 8) * (Math.min(wPx, hPx) / 2);

	if (el.reverse) {
		return {
			backgroundColor: isFilled ? "#ffffff" : "transparent",
			border: isFilled
				? "none"
				: `${Math.max(1, Number(el.thickness_mm || 0.4) * PX_PER_MM_BASE)}px solid #ffffff`,
			borderRadius: `${radiusPx}px`,
		};
	}

	const colorHex = isWhite ? "#ffffff" : "#000000";
	if (isFilled) {
		return {
			backgroundColor: colorHex,
			border: "none",
			borderRadius: `${radiusPx}px`,
		};
	}

	const thicknessPx = Math.max(1, Number(el.thickness_mm || 0.4) * PX_PER_MM_BASE);
	return {
		backgroundColor: "transparent",
		border: `${thicknessPx}px solid ${colorHex}`,
		borderRadius: `${radiusPx}px`,
	};
}

function isSafePngDataUri(value) {
	return typeof value === "string" && value.startsWith("data:image/png;base64,");
}

function renderBarcode1d(el) {
	const svgEl = svgRefs.get(el.id);
	const resolved = resolveValue(el.content).trim();
	const symbology = String(el.symbology || "code128").toLowerCase();
	const format = JSBARCODE_FORMATS[symbology] || "CODE128";

	if (!resolved || DATA_TOKEN_TEST_RE.test(resolved)) {
		delete barcodeErrors[el.id];
		barcodePlaceholders[el.id] = resolved || "Boş barkod";
		return;
	}

	delete barcodePlaceholders[el.id];
	if (!svgEl) return;

	try {
		const elHeightPx = Math.max(16, Number(el.h || 12) * PX_PER_MM_BASE);
		const showText = el.show_text !== false;
		const fontSizePx = showText ? Math.max(7, Math.round(2.4 * PX_PER_MM_BASE)) : 0;
		const barHeightPx = Math.max(10, Math.round(elHeightPx - (showText ? fontSizePx + 4 : 0)));
		const moduleWidth = Math.max(1, Math.min(5, parseInt(el.module_width ?? 2, 10) || 2));
		const dpi = Number(props.state.meta.value?.dpi || 203);
		const dotPx = PX_PER_MM_BASE / (dpi / 25.4);
		const barWidth = Math.max(0.5, moduleWidth * dotPx);

		JsBarcode(svgEl, resolved, {
			format,
			width: barWidth,
			height: barHeightPx,
			displayValue: showText,
			fontSize: fontSizePx,
			textMargin: 2,
			margin: 0,
			background: "transparent",
			lineColor: "#000000",
		});
		svgEl.setAttribute("preserveAspectRatio", "xMidYMid meet");
		svgEl.style.width = "100%";
		svgEl.style.height = "100%";
		delete barcodeErrors[el.id];
	} catch (err) {
		if (symbology === "ean13") {
			barcodeErrors[el.id] = `Geçersiz EAN-13: "${resolved}"`;
		} else {
			barcodeErrors[el.id] = err?.message || `Barkod hatası (${format})`;
		}
	}
}

function renderBarcode2d(el) {
	const canvasEl = canvasRefs.get(el.id);
	const resolved = resolveValue(el.content).trim();
	const symbology = String(el.symbology || "qr").toLowerCase();
	const isPlaceholder = !resolved || DATA_TOKEN_TEST_RE.test(resolved);
	const renderText = isPlaceholder ? "SAMPLE" : resolved;

	if (isPlaceholder) {
		barcodePlaceholders[el.id] = resolved || "SAMPLE";
	} else {
		delete barcodePlaceholders[el.id];
	}

	if (!canvasEl) return;

	try {
		const opts = {
			bcid: symbology === "datamatrix" ? "datamatrix" : "qrcode",
			text: renderText,
			scale: Math.max(1, Math.min(10, parseInt(el.magnification ?? 4, 10) || 4)),
			includetext: false,
			padding: 0,
		};
		if (symbology !== "datamatrix") {
			const ec = String(el.error_correction || "M").toUpperCase();
			if (["L", "M", "Q", "H"].includes(ec)) {
				opts.eclevel = ec;
			}
		}
		bwipjs.toCanvas(canvasEl, opts);
		delete barcodeErrors[el.id];
	} catch (err) {
		barcodeErrors[el.id] = err?.message || "2D barkod oluşturulamadı.";
	}
}

function renderAllBarcodes() {
	const activeIds = new Set();
	for (const el of elements.value) {
		if (!el?.id) continue;
		activeIds.add(el.id);
		if (el.type === "barcode_1d") {
			renderBarcode1d(el);
		} else if (el.type === "barcode_2d") {
			renderBarcode2d(el);
		}
	}

	for (const key of Object.keys(barcodeErrors)) {
		if (!activeIds.has(key)) delete barcodeErrors[key];
	}
	for (const key of Object.keys(barcodePlaceholders)) {
		if (!activeIds.has(key)) delete barcodePlaceholders[key];
	}
}

watch(
	() => [
		props.state.layout.value,
		props.state.meta.value,
		effectiveContext.value,
	],
	async () => {
		await nextTick();
		renderAllBarcodes();
	},
	{ deep: true, flush: "post" }
);

onMounted(async () => {
	await nextTick();
	renderAllBarcodes();
});
</script>

<template>
	<div class="zd-preview-pane">
		<div class="zd-pane-header">
			<span>Canlı Önizleme</span>
			<span class="zd-pane-meta">
				<template v-if="previewDocname">
					Kayıt: <strong>{{ previewDocname }}</strong>
				</template>
				<template v-else-if="isPlaceholderMode">
					Yer tutucu önizleme
				</template>
				<template v-else>
					Örnek değerler
				</template>
				· %{{ Math.round(zoom * 100) }}
			</span>
		</div>

		<div class="zd-preview-scroll">
			<div v-if="isPlaceholderMode" class="zd-preview-banner">
				Henüz canlı kayıt seçilmedi — önizlemede yer tutucular gösteriliyor.
			</div>

			<div class="zd-preview-stage">
				<div
					class="zd-preview-sizer"
					:style="{
						width: `${scaledWidthPx}px`,
						height: `${scaledHeightPx}px`,
					}"
				>
					<div
						class="zd-preview-label"
						:style="{
							width: `${baseWidthPx}px`,
							height: `${baseHeightPx}px`,
							transform: `scale(${zoom})`,
							transformOrigin: 'top left',
						}"
					>
					<div
						v-for="(el, idx) in elements"
						:key="el.id"
						class="zd-pv-el"
						:style="getElementFrameStyle(el, idx)"
					>
						<!-- Text -->
						<div v-if="el.type === 'text'" class="zd-pv-text-wrap" :style="getTextContainerStyle(el)">
							<div class="zd-pv-text" :style="getTextStyle(el)">
								{{ resolveValue(el.content) }}
							</div>
						</div>

						<!-- 1D Barcode -->
						<div v-else-if="el.type === 'barcode_1d'" class="zd-pv-bc1d">
							<div v-if="barcodePlaceholders[el.id]" class="zd-bc-fallback zd-bc-placeholder">
								<span class="zd-bc-fallback-sym">{{ String(el.symbology || "code128").toUpperCase() }}</span>
								<span class="zd-bc-fallback-text">{{ barcodePlaceholders[el.id] }}</span>
							</div>
							<div v-else-if="barcodeErrors[el.id]" class="zd-bc-fallback zd-bc-error" :title="barcodeErrors[el.id]">
								<span class="zd-bc-fallback-sym">HATA</span>
								<span class="zd-bc-fallback-text">{{ barcodeErrors[el.id] }}</span>
							</div>
							<svg
								v-show="!barcodePlaceholders[el.id] && !barcodeErrors[el.id]"
								:ref="(node) => setSvgRef(el.id, node)"
								class="zd-bc-svg"
							/>
						</div>

						<!-- 2D Barcode -->
						<div v-else-if="el.type === 'barcode_2d'" class="zd-pv-bc2d">
							<div v-if="barcodeErrors[el.id]" class="zd-bc-fallback zd-bc-error" :title="barcodeErrors[el.id]">
								<span class="zd-bc-fallback-sym">HATA</span>
								<span class="zd-bc-fallback-text">{{ barcodeErrors[el.id] }}</span>
							</div>
							<canvas
								v-show="!barcodeErrors[el.id]"
								:ref="(node) => setCanvasRef(el.id, node)"
								class="zd-bc-canvas"
							/>
							<span
								v-if="!barcodeErrors[el.id] && barcodePlaceholders[el.id]"
								class="zd-sample-pill"
							>
								Örnek
							</span>
						</div>

						<!-- Line / Box -->
						<div
							v-else-if="el.type === 'line' || el.type === 'box'"
							class="zd-pv-shape"
							:style="getShapeStyle(el)"
						/>

						<!-- Image -->
						<div v-else-if="el.type === 'image'" class="zd-pv-image">
							<img
								v-if="isSafePngDataUri(el.preview_png_base64)"
								:src="el.preview_png_base64"
								alt="Monokrom etiket görseli"
								class="zd-pv-img"
							/>
							<div v-else class="zd-bc-fallback zd-bc-placeholder">
								<span class="zd-bc-fallback-text">Görsel yok</span>
							</div>
						</div>
					</div>
				</div>
				</div>
			</div>

			<div class="zd-preview-caption">
				{{ labelWidthMm }} × {{ labelHeightMm }} mm · {{ state.meta.value.dpi }} DPI
				<template v-if="state.dataSources.value?.child_table?.enabled && previewDocname">
					· Satır {{ state.previewRowIndex.value + 1 }} / {{ state.previewRowCount.value }}
				</template>
			</div>
		</div>
	</div>
</template>

<style scoped>
.zd-preview-pane {
	display: flex;
	flex-direction: column;
	height: 100%;
	min-height: 0;
	min-width: 0;
}

.zd-pane-header {
	height: 36px;
	padding: 0 12px;
	display: flex;
	align-items: center;
	justify-content: space-between;
	gap: 8px;
	font-size: 12px;
	font-weight: 600;
	background: var(--card-bg, #ffffff);
	border-bottom: 1px solid var(--border-color, #d1d8dd);
	color: var(--text-color, #1f272e);
	flex-shrink: 0;
}

.zd-pane-meta {
	font-size: 11px;
	font-weight: 400;
	color: var(--text-muted, #687178);
	white-space: nowrap;
	overflow: hidden;
	text-overflow: ellipsis;
}

.zd-preview-scroll {
	flex: 1;
	min-height: 0;
	overflow: auto;
	display: flex;
	flex-direction: column;
	align-items: flex-start;
	gap: 12px;
	padding: 20px;
	background: var(--bg-color, #e9ecef);
}

.zd-preview-banner {
	align-self: center;
	max-width: 100%;
	padding: 5px 10px;
	border-radius: 6px;
	border: 1px solid var(--border-color, #d1d8dd);
	background: var(--card-bg, #ffffff);
	font-size: 11px;
	color: var(--text-muted, #687178);
	text-align: center;
}

.zd-preview-stage {
	display: flex;
	align-items: center;
	justify-content: center;
	margin: auto;
	flex-shrink: 0;
}

.zd-preview-sizer {
	position: relative;
	flex-shrink: 0;
}

.zd-preview-label {
	position: relative;
	background: #ffffff;
	border: 1px solid #cfd8e3;
	border-radius: 2px;
	box-shadow: 0 8px 24px rgba(15, 23, 42, 0.12), 0 1px 3px rgba(15, 23, 42, 0.08);
	overflow: hidden;
	flex-shrink: 0;
}

.zd-pv-el {
	position: absolute;
	box-sizing: border-box;
	pointer-events: none;
}

.zd-pv-text-wrap {
	width: 100%;
	height: 100%;
	overflow: hidden;
}

.zd-pv-text {
	width: 100%;
	height: auto;
	max-height: 100%;
	display: -webkit-box;
	-webkit-box-orient: vertical;
	overflow: hidden;
	white-space: pre-wrap;
	word-break: break-word;
	padding: 0;
}

.zd-pv-bc1d,
.zd-pv-bc2d {
	position: relative;
	width: 100%;
	height: 100%;
	display: flex;
	align-items: center;
	justify-content: center;
	overflow: hidden;
}

.zd-bc-svg {
	width: 100%;
	height: 100%;
	display: block;
}

.zd-bc-canvas {
	width: 100%;
	height: 100%;
	object-fit: contain;
	image-rendering: pixelated;
	display: block;
}

.zd-sample-pill {
	position: absolute;
	bottom: 1px;
	right: 1px;
	padding: 0 3px;
	font-size: 8px;
	font-weight: 600;
	border-radius: 2px;
	background: rgba(15, 23, 42, 0.72);
	color: #ffffff;
}

.zd-bc-fallback {
	width: 100%;
	height: 100%;
	display: flex;
	flex-direction: column;
	align-items: center;
	justify-content: center;
	gap: 2px;
	padding: 2px 4px;
	text-align: center;
	border-radius: 3px;
	overflow: hidden;
}

.zd-bc-placeholder {
	background: #f1f5f9;
	border: 1px dashed #94a3b8;
	color: #475569;
}

.zd-bc-error {
	background: #fef2f2;
	border: 1px solid #ef4444;
	color: #b91c1c;
}

.zd-bc-fallback-sym {
	font-size: 8px;
	font-weight: 700;
	letter-spacing: 0.04em;
}

.zd-bc-fallback-text {
	font-size: 9px;
	line-height: 1.2;
	max-width: 100%;
	overflow: hidden;
	text-overflow: ellipsis;
	white-space: nowrap;
	font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
}

.zd-pv-shape {
	width: 100%;
	height: 100%;
	box-sizing: border-box;
}

.zd-pv-image {
	width: 100%;
	height: 100%;
	overflow: hidden;
}

.zd-pv-img {
	width: 100%;
	height: 100%;
	object-fit: fill;
	image-rendering: pixelated;
	display: block;
}

.zd-preview-caption {
	font-size: 11px;
	color: var(--text-muted, #687178);
	text-align: center;
}
</style>
