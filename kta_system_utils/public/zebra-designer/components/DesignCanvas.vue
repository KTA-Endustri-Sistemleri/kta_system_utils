<script setup>
import { computed, onBeforeUnmount, ref } from "vue";

const props = defineProps({
	state: {
		type: Object,
		required: true,
	},
});

const PX_PER_MM_BASE = 3.78;
const SNAP_TOLERANCE_MM = 0.8;
const RULER_SIZE_PX = 28;
const ALLOWED_ELEMENT_TYPES = new Set([
	"text",
	"barcode_1d",
	"barcode_2d",
	"line",
	"box",
	"image",
]);
const DATA_TOKEN_SPLIT_RE = /(\{data\.[A-Za-z_][A-Za-z0-9_.]*\})/g;
const DATA_TOKEN_EXACT_RE = /^\{data\.[A-Za-z_][A-Za-z0-9_.]*\}$/;
const RESIZE_HANDLES = ["nw", "n", "ne", "e", "se", "s", "sw", "w"];
const ROTATION_DEGREES = {
	N: 0,
	R: 90,
	I: 180,
	B: 270,
};
const TYPE_LABELS = {
	text: "Metin",
	barcode_1d: "Barkod 1D",
	barcode_2d: "Barkod 2D",
	line: "Çizgi",
	box: "Kutu",
	image: "Görsel",
};

const labelRef = ref(null);
const scrollRef = ref(null);
const isDragOver = ref(false);
const activeGuides = ref({ x: null, y: null });
const cursorMm = ref(null);

let interaction = null;

const zoom = computed(() => Number(props.state.zoom.value || 1));
const pxPerMm = computed(() => PX_PER_MM_BASE * zoom.value);
const labelWidthMm = computed(() => Math.max(5, Number(props.state.meta.value?.label_width_mm || 100)));
const labelHeightMm = computed(() => Math.max(5, Number(props.state.meta.value?.label_height_mm || 50)));
const baseWidthPx = computed(() => labelWidthMm.value * PX_PER_MM_BASE);
const baseHeightPx = computed(() => labelHeightMm.value * PX_PER_MM_BASE);
const labelWidthPx = computed(() => labelWidthMm.value * pxPerMm.value);
const labelHeightPx = computed(() => labelHeightMm.value * pxPerMm.value);
const gridEnabled = computed(() => Boolean(props.state.gridEnabled.value));
const gridSizeMm = computed(() => Math.max(0.5, Number(props.state.gridSizeMm.value || 2)));
const snapEnabled = computed(() => Boolean(props.state.snapEnabled.value));
const elements = computed(() => props.state.layout.value?.elements || []);
const selectedId = computed(() => props.state.selectedId.value);

const labelStyle = computed(() => {
	const style = {
		width: `${baseWidthPx.value}px`,
		height: `${baseHeightPx.value}px`,
		transform: `scale(${zoom.value})`,
		transformOrigin: "top left",
		"--zd-zoom": String(zoom.value),
	};
	if (gridEnabled.value) {
		const stepPx = gridSizeMm.value * PX_PER_MM_BASE;
		const majorPx = stepPx * 5;
		style.backgroundImage = [
			"linear-gradient(to right, rgba(36, 144, 239, 0.16) 1px, transparent 1px)",
			"linear-gradient(to bottom, rgba(36, 144, 239, 0.16) 1px, transparent 1px)",
			"linear-gradient(to right, rgba(36, 144, 239, 0.08) 1px, transparent 1px)",
			"linear-gradient(to bottom, rgba(36, 144, 239, 0.08) 1px, transparent 1px)",
		].join(", ");
		style.backgroundSize = `${majorPx}px ${majorPx}px, ${majorPx}px ${majorPx}px, ${stepPx}px ${stepPx}px, ${stepPx}px ${stepPx}px`;
	}
	return style;
});

function buildTicks(maxMm) {
	const limit = Math.min(400, Math.ceil(maxMm));
	const step = pxPerMm.value < 2.6 ? 5 : 1;
	const ticks = [];
	for (let mm = 0; mm <= limit; mm += step) {
		const isMajor = mm % 10 === 0;
		const isMedium = !isMajor && mm % 5 === 0;
		ticks.push({
			mm,
			pos: mm * pxPerMm.value,
			kind: isMajor ? "major" : isMedium ? "medium" : "minor",
			showLabel: isMajor && (pxPerMm.value >= 2 || mm % 20 === 0),
		});
	}
	return ticks;
}

const xTicks = computed(() => buildTicks(labelWidthMm.value));
const yTicks = computed(() => buildTicks(labelHeightMm.value));

function roundMm(value) {
	return Math.round(Number(value || 0) * 100) / 100;
}

function snapToGrid(value) {
	const g = gridSizeMm.value;
	return roundMm(Math.round(value / g) * g);
}

function getRotationDeg(rotation) {
	const key = String(rotation || "N").toUpperCase();
	return ROTATION_DEGREES[key] ?? 0;
}

function getElementStyle(el, idx) {
	const deg = getRotationDeg(el.rotation);
	return {
		left: `${Number(el.x || 0) * PX_PER_MM_BASE}px`,
		top: `${Number(el.y || 0) * PX_PER_MM_BASE}px`,
		width: `${Math.max(1, Number(el.w || 0) * PX_PER_MM_BASE)}px`,
		height: `${Math.max(1, Number(el.h || 0) * PX_PER_MM_BASE)}px`,
		zIndex: idx + 1,
		transform: deg ? `rotate(${deg}deg)` : "none",
		transformOrigin: "center center",
	};
}

function getTextContainerStyle(el) {
	const valignMap = { T: "flex-start", M: "center", B: "flex-end" };
	const valign = String(el.valign || "T").toUpperCase();
	return {
		justifyContent: valignMap[valign] || "flex-start",
	};
}

function getTextPreviewStyle(el) {
	const fhMm = Math.max(1, Number(el.font_height_mm || 4));
	const alignMap = { L: "left", C: "center", R: "right" };
	const maxLines = Math.max(1, parseInt(el.max_lines ?? 1, 10) || 1);
	const style = {
		fontSize: `${Math.max(4, fhMm * PX_PER_MM_BASE)}px`,
		lineHeight: "1.08",
		textAlign: alignMap[String(el.align || "L").toUpperCase()] || "left",
		whiteSpace: maxLines === 1 ? "nowrap" : "pre-wrap",
		fontFamily:
			el.font === "D" || el.font === "E"
				? '"Courier New", ui-monospace, monospace'
				: '"Arial", "Helvetica Neue", Helvetica, sans-serif',
	};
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

function getShapePreviewStyle(el) {
	const isFilled = Boolean(el.filled);
	const colorHex = String(el.color || "B").toUpperCase() === "W" ? "#ffffff" : "#111827";
	const wPx = Math.max(1, Number(el.w || 0) * PX_PER_MM_BASE);
	const hPx = Math.max(1, Number(el.h || 0) * PX_PER_MM_BASE);
	const rounding = Math.max(0, Math.min(8, Number(el.rounding || 0)));
	const radiusPx = (rounding / 8) * (Math.min(wPx, hPx) / 2);

	if (isFilled || el.type === "line") {
		return {
			backgroundColor: colorHex,
			border: colorHex === "#ffffff" ? "1px solid #9ca3af" : "none",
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

function tokenizeContent(raw) {
	const text = raw === null || raw === undefined ? "" : String(raw);
	if (!text) return [];
	return text
		.split(DATA_TOKEN_SPLIT_RE)
		.filter(Boolean)
		.map((part) => ({
			isToken: DATA_TOKEN_EXACT_RE.test(part),
			value: part,
		}));
}

function isSafePngDataUri(value) {
	return typeof value === "string" && value.startsWith("data:image/png;base64,");
}

function getElementTooltip(el) {
	const typeLabel = TYPE_LABELS[el.type] || el.type;
	return `${typeLabel} · (${roundMm(el.x)}, ${roundMm(el.y)}) mm · ${roundMm(el.w)}×${roundMm(el.h)} mm`;
}

function getSymbologyLabel(el) {
	const sym = String(el.symbology || "").toLowerCase();
	if (sym === "code128") return "CODE 128";
	if (sym === "ean13") return "EAN-13";
	if (sym === "code39") return "CODE 39";
	if (sym === "qr") return "QR";
	if (sym === "datamatrix") return "DM";
	return sym.toUpperCase();
}

function computeSmartSnap(id, x, y, w, h) {
	const otherElements = elements.value.filter((item) => item.id !== id);
	const xTargets = [0, labelWidthMm.value / 2, labelWidthMm.value];
	const yTargets = [0, labelHeightMm.value / 2, labelHeightMm.value];

	for (const other of otherElements) {
		const ox = Number(other.x || 0);
		const oy = Number(other.y || 0);
		const ow = Number(other.w || 0);
		const oh = Number(other.h || 0);
		xTargets.push(ox, ox + ow / 2, ox + ow);
		yTargets.push(oy, oy + oh / 2, oy + oh);
	}

	const xAnchors = [
		{ offset: 0, value: x },
		{ offset: w / 2, value: x + w / 2 },
		{ offset: w, value: x + w },
	];
	const yAnchors = [
		{ offset: 0, value: y },
		{ offset: h / 2, value: y + h / 2 },
		{ offset: h, value: y + h },
	];

	let bestX = null;
	for (const anchor of xAnchors) {
		for (const target of xTargets) {
			const diff = target - anchor.value;
			const absDiff = Math.abs(diff);
			if (absDiff <= SNAP_TOLERANCE_MM && (!bestX || absDiff < bestX.absDiff)) {
				bestX = { absDiff, value: target - anchor.offset, guide: target };
			}
		}
	}

	let bestY = null;
	for (const anchor of yAnchors) {
		for (const target of yTargets) {
			const diff = target - anchor.value;
			const absDiff = Math.abs(diff);
			if (absDiff <= SNAP_TOLERANCE_MM && (!bestY || absDiff < bestY.absDiff)) {
				bestY = { absDiff, value: target - anchor.offset, guide: target };
			}
		}
	}

	return {
		x: bestX ? roundMm(bestX.value) : null,
		y: bestY ? roundMm(bestY.value) : null,
		guideX: bestX ? bestX.guide : null,
		guideY: bestY ? bestY.guide : null,
	};
}

function attachWindowPointerListeners() {
	window.addEventListener("pointermove", onWindowPointerMove);
	window.addEventListener("pointerup", onWindowPointerUp);
	window.addEventListener("pointercancel", onWindowPointerUp);
}

function detachWindowPointerListeners() {
	window.removeEventListener("pointermove", onWindowPointerMove);
	window.removeEventListener("pointerup", onWindowPointerUp);
	window.removeEventListener("pointercancel", onWindowPointerUp);
}

function startMove(event, el) {
	if (event.button !== 0) return;
	event.stopPropagation();
	props.state.selectedId.value = el.id;

	interaction = {
		mode: "move",
		id: el.id,
		pointerId: event.pointerId,
		startClientX: event.clientX,
		startClientY: event.clientY,
		origX: Number(el.x || 0),
		origY: Number(el.y || 0),
		origW: Number(el.w || 0),
		origH: Number(el.h || 0),
		lastX: Number(el.x || 0),
		lastY: Number(el.y || 0),
	};
	attachWindowPointerListeners();
}

function startResize(event, el, handle) {
	if (event.button !== 0) return;
	event.stopPropagation();
	event.preventDefault();
	props.state.selectedId.value = el.id;

	interaction = {
		mode: "resize",
		handle,
		id: el.id,
		type: el.type,
		pointerId: event.pointerId,
		startClientX: event.clientX,
		startClientY: event.clientY,
		origX: Number(el.x || 0),
		origY: Number(el.y || 0),
		origW: Number(el.w || 0),
		origH: Number(el.h || 0),
		lastX: Number(el.x || 0),
		lastY: Number(el.y || 0),
		lastW: Number(el.w || 0),
		lastH: Number(el.h || 0),
	};
	attachWindowPointerListeners();
}

function onWindowPointerMove(event) {
	if (!interaction || event.pointerId !== interaction.pointerId) return;

	const dxMm = (event.clientX - interaction.startClientX) / pxPerMm.value;
	const dyMm = (event.clientY - interaction.startClientY) / pxPerMm.value;

	if (interaction.mode === "move") {
		let nextX = interaction.origX + dxMm;
		let nextY = interaction.origY + dyMm;
		let guideX = null;
		let guideY = null;

		if (snapEnabled.value) {
			const smart = computeSmartSnap(
				interaction.id,
				nextX,
				nextY,
				interaction.origW,
				interaction.origH
			);
			if (smart.x !== null) {
				nextX = smart.x;
				guideX = smart.guideX;
			} else {
				nextX = snapToGrid(nextX);
			}
			if (smart.y !== null) {
				nextY = smart.y;
				guideY = smart.guideY;
			} else {
				nextY = snapToGrid(nextY);
			}
		} else {
			nextX = roundMm(nextX);
			nextY = roundMm(nextY);
		}

		activeGuides.value = { x: guideX, y: guideY };

		if (nextX !== interaction.lastX || nextY !== interaction.lastY) {
			interaction.lastX = nextX;
			interaction.lastY = nextY;
			props.state.updateElement(
				interaction.id,
				{ x: nextX, y: nextY },
				{ recordHistory: false }
			);
		}
		return;
	}

	if (interaction.mode === "resize") {
		const { handle, origX, origY, origW, origH, type } = interaction;
		const minW = type === "line" ? 0.5 : 2;
		const minH = type === "line" ? 0.5 : 2;
		let nextX = origX;
		let nextY = origY;
		let nextW = origW;
		let nextH = origH;

		if (handle.includes("e")) {
			const rawRight = origX + origW + dxMm;
			const right = snapEnabled.value ? snapToGrid(rawRight) : roundMm(rawRight);
			nextW = Math.max(minW, roundMm(right - origX));
		}
		if (handle.includes("w")) {
			const anchorRight = origX + origW;
			const rawLeft = origX + dxMm;
			const left = snapEnabled.value ? snapToGrid(rawLeft) : roundMm(rawLeft);
			const clampedLeft = Math.min(anchorRight - minW, left);
			nextX = roundMm(clampedLeft);
			nextW = Math.max(minW, roundMm(anchorRight - clampedLeft));
		}
		if (handle.includes("s")) {
			const rawBottom = origY + origH + dyMm;
			const bottom = snapEnabled.value ? snapToGrid(rawBottom) : roundMm(rawBottom);
			nextH = Math.max(minH, roundMm(bottom - origY));
		}
		if (handle.includes("n")) {
			const anchorBottom = origY + origH;
			const rawTop = origY + dyMm;
			const top = snapEnabled.value ? snapToGrid(rawTop) : roundMm(rawTop);
			const clampedTop = Math.min(anchorBottom - minH, top);
			nextY = roundMm(clampedTop);
			nextH = Math.max(minH, roundMm(anchorBottom - clampedTop));
		}

		activeGuides.value = { x: null, y: null };
		if (
			nextX !== interaction.lastX ||
			nextY !== interaction.lastY ||
			nextW !== interaction.lastW ||
			nextH !== interaction.lastH
		) {
			interaction.lastX = nextX;
			interaction.lastY = nextY;
			interaction.lastW = nextW;
			interaction.lastH = nextH;
			props.state.updateElement(
				interaction.id,
				{ x: nextX, y: nextY, w: nextW, h: nextH },
				{ recordHistory: false }
			);
		}
	}
}

function onWindowPointerUp(event) {
	if (!interaction || event.pointerId !== interaction.pointerId) return;
	const didChange =
		interaction.mode === "resize"
			? interaction.lastX !== interaction.origX ||
				interaction.lastY !== interaction.origY ||
				interaction.lastW !== interaction.origW ||
				interaction.lastH !== interaction.origH
			: interaction.lastX !== interaction.origX ||
				interaction.lastY !== interaction.origY;
	interaction = null;
	activeGuides.value = { x: null, y: null };
	detachWindowPointerListeners();
	if (didChange) {
		props.state.pushHistory();
	}
}

function onLabelPointerDown() {
	props.state.selectedId.value = null;
}

function onLabelPointerMove(event) {
	if (!labelRef.value) return;
	const rect = labelRef.value.getBoundingClientRect();
	cursorMm.value = {
		x: roundMm((event.clientX - rect.left) / pxPerMm.value),
		y: roundMm((event.clientY - rect.top) / pxPerMm.value),
	};
}

function onLabelPointerLeave() {
	cursorMm.value = null;
}

function onDragOver(event) {
	if (!event.dataTransfer) return;
	const types = Array.from(event.dataTransfer.types || []);
	if (
		types.includes("application/x-zebra-element") ||
		types.includes("application/x-zebra-binding")
	) {
		event.preventDefault();
		event.dataTransfer.dropEffect = "copy";
		isDragOver.value = true;
	}
}

function onDragLeave(event) {
	if (event.currentTarget && !event.currentTarget.contains(event.relatedTarget)) {
		isDragOver.value = false;
	}
}

function getDropCoordsMm(event) {
	if (!labelRef.value) return { x: 5, y: 5 };
	const rect = labelRef.value.getBoundingClientRect();
	let x = (event.clientX - rect.left) / pxPerMm.value;
	let y = (event.clientY - rect.top) / pxPerMm.value;
	x = Math.max(0, Math.min(Math.max(0, labelWidthMm.value - 2), x));
	y = Math.max(0, Math.min(Math.max(0, labelHeightMm.value - 2), y));
	if (snapEnabled.value) {
		x = snapToGrid(x);
		y = snapToGrid(y);
	} else {
		x = roundMm(x);
		y = roundMm(y);
	}
	return { x, y };
}

function onDrop(event) {
	isDragOver.value = false;
	if (!event.dataTransfer) return;

	const rawBinding = event.dataTransfer.getData("application/x-zebra-binding");
	const rawElement = event.dataTransfer.getData("application/x-zebra-element");
	if (!rawBinding && !rawElement) return;

	event.preventDefault();
	const pos = getDropCoordsMm(event);

	if (rawBinding) {
		try {
			const payload = JSON.parse(rawBinding);
			const binding = typeof payload?.binding === "string" ? payload.binding.trim() : "";
			if (binding) {
				props.state.addElement("text", {
					...pos,
					content: binding,
				});
			}
		} catch {
			// Ignore malformed drag payload
		}
		return;
	}

	if (rawElement) {
		try {
			const payload = JSON.parse(rawElement);
			const type = payload?.type;
			if (!ALLOWED_ELEMENT_TYPES.has(type)) return;
			const overrides = { ...pos };
			if ((type === "barcode_1d" || type === "barcode_2d") && payload?.symbology) {
				overrides.symbology = payload.symbology;
			}
			props.state.addElement(type, overrides);
		} catch {
			// Ignore malformed drag payload
		}
	}
}

onBeforeUnmount(() => {
	detachWindowPointerListeners();
});
</script>

<template>
	<div class="zd-design-pane">
		<div class="zd-pane-header">
			<span>Tasarım Tuvali</span>
			<span class="zd-pane-meta">
				{{ labelWidthMm }} × {{ labelHeightMm }} mm · {{ state.meta.value.dpi }} DPI ·
				%{{ Math.round(zoom * 100) }}
				<template v-if="cursorMm">
					· X: {{ cursorMm.x.toFixed(1) }} / Y: {{ cursorMm.y.toFixed(1) }} mm
				</template>
			</span>
		</div>

		<div
			ref="scrollRef"
			class="zd-canvas-scroll"
			@pointerdown.self="onLabelPointerDown"
		>
			<div
				class="zd-ruler-grid"
				:style="{
					gridTemplateColumns: `${RULER_SIZE_PX}px ${labelWidthPx + 40}px`,
					gridTemplateRows: `${RULER_SIZE_PX}px ${labelHeightPx + 40}px`,
				}"
				@pointerdown.self="onLabelPointerDown"
			>
				<!-- Corner square -->
				<div class="zd-ruler-corner">mm</div>

				<!-- Top horizontal mm ruler -->
				<div class="zd-ruler zd-ruler-top">
					<div
						v-for="tick in xTicks"
						:key="`x-${tick.mm}`"
						class="zd-tick-x"
						:class="`zd-tick-${tick.kind}`"
						:style="{ left: `${tick.pos}px` }"
					>
						<span v-if="tick.showLabel" class="zd-tick-label-x">{{ tick.mm }}</span>
					</div>
				</div>

				<!-- Left vertical mm ruler -->
				<div class="zd-ruler zd-ruler-left">
					<div
						v-for="tick in yTicks"
						:key="`y-${tick.mm}`"
						class="zd-tick-y"
						:class="`zd-tick-${tick.kind}`"
						:style="{ top: `${tick.pos}px` }"
					>
						<span v-if="tick.showLabel" class="zd-tick-label-y">{{ tick.mm }}</span>
					</div>
				</div>

				<!-- Label design surface cell -->
				<div class="zd-canvas-cell" @pointerdown.self="onLabelPointerDown">
					<div
						class="zd-label-sizer"
						:style="{
							width: `${labelWidthPx}px`,
							height: `${labelHeightPx}px`,
						}"
					>
					<div
						ref="labelRef"
						class="zd-label-surface"
						:class="{ 'is-drag-over': isDragOver }"
						:style="labelStyle"
						@pointerdown.self="onLabelPointerDown"
						@pointermove="onLabelPointerMove"
						@pointerleave="onLabelPointerLeave"
						@dragover="onDragOver"
						@dragleave="onDragLeave"
						@drop="onDrop"
					>
					<!-- Smart alignment guide lines -->
					<div
						v-if="activeGuides.x !== null"
						class="zd-guide zd-guide-v"
						:style="{ left: `${activeGuides.x * PX_PER_MM_BASE}px` }"
					/>
					<div
						v-if="activeGuides.y !== null"
						class="zd-guide zd-guide-h"
						:style="{ top: `${activeGuides.y * PX_PER_MM_BASE}px` }"
					/>

					<!-- Elements -->
					<div
						v-for="(el, idx) in elements"
						:key="el.id"
						class="zd-el"
						:class="[
							`zd-el-${el.type}`,
							{
								'is-selected': el.id === selectedId,
								'is-reverse': Boolean(el.reverse),
							},
						]"
						:style="getElementStyle(el, idx)"
						:title="getElementTooltip(el)"
						@pointerdown="startMove($event, el)"
					>
						<!-- Text element -->
						<div
							v-if="el.type === 'text'"
							class="zd-el-text-body"
							:class="{ 'is-reverse-text': Boolean(el.reverse) }"
							:style="getTextContainerStyle(el)"
						>
							<div class="zd-el-text-inner" :style="getTextPreviewStyle(el)">
								<template v-for="(part, pIdx) in tokenizeContent(el.content)" :key="pIdx">
									<span v-if="part.isToken" class="zd-token-badge">{{ part.value }}</span>
									<span v-else>{{ part.value }}</span>
								</template>
								<span v-if="!el.content" class="zd-empty-label">Metin</span>
							</div>
						</div>

						<!-- 1D Barcode element -->
						<div v-else-if="el.type === 'barcode_1d'" class="zd-el-bc1d-body">
							<svg class="zd-bc1d-schematic" viewBox="0 0 100 32" preserveAspectRatio="none" aria-hidden="true">
								<rect x="0" y="0" width="3" height="32" />
								<rect x="5" y="0" width="1.5" height="32" />
								<rect x="9" y="0" width="4" height="32" />
								<rect x="16" y="0" width="2" height="32" />
								<rect x="20" y="0" width="1.5" height="32" />
								<rect x="24" y="0" width="3.5" height="32" />
								<rect x="31" y="0" width="2" height="32" />
								<rect x="35" y="0" width="5" height="32" />
								<rect x="43" y="0" width="1.5" height="32" />
								<rect x="47" y="0" width="3" height="32" />
								<rect x="53" y="0" width="2" height="32" />
								<rect x="58" y="0" width="4" height="32" />
								<rect x="65" y="0" width="1.5" height="32" />
								<rect x="69" y="0" width="3" height="32" />
								<rect x="75" y="0" width="2.5" height="32" />
								<rect x="80" y="0" width="4.5" height="32" />
								<rect x="87" y="0" width="1.5" height="32" />
								<rect x="91" y="0" width="3" height="32" />
								<rect x="97" y="0" width="3" height="32" />
							</svg>
							<div class="zd-bc-overlay">
								<span class="zd-sym-chip">{{ getSymbologyLabel(el) }}</span>
								<span class="zd-bc-content">{{ el.content || "Boş" }}</span>
							</div>
						</div>

						<!-- 2D Barcode element -->
						<div v-else-if="el.type === 'barcode_2d'" class="zd-el-bc2d-body">
							<svg v-if="el.symbology !== 'datamatrix'" class="zd-bc2d-schematic" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
								<path d="M2 2h8v8H2V2zm2 2v4h4V4H4zm10-2h8v8h-8V2zm2 2v4h4V4h-4zM2 14h8v8H2v-8zm2 2v4h4v-4H4zm10-2h3v3h-3v-3zm5 0h3v3h-3v-3zm-5 5h3v3h-3v-3zm5 0h3v3h-3v-3z" />
							</svg>
							<svg v-else class="zd-bc2d-schematic" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
								<rect x="2" y="2" width="3" height="20" />
								<rect x="2" y="19" width="20" height="3" />
								<rect x="7" y="2" width="3" height="3" />
								<rect x="13" y="2" width="3" height="3" />
								<rect x="19" y="2" width="3" height="3" />
								<rect x="19" y="8" width="3" height="3" />
								<rect x="19" y="14" width="3" height="3" />
								<rect x="8" y="8" width="4" height="4" />
								<rect x="13" y="12" width="4" height="4" />
								<rect x="7" y="14" width="3" height="3" />
							</svg>
							<div class="zd-bc2d-caption">
								<span class="zd-sym-chip">{{ getSymbologyLabel(el) }}</span>
							</div>
						</div>

						<!-- Line / Box shape element -->
						<div
							v-else-if="el.type === 'line' || el.type === 'box'"
							class="zd-el-shape-body"
							:style="getShapePreviewStyle(el)"
						/>

						<!-- Image element -->
						<div v-else-if="el.type === 'image'" class="zd-el-image-body">
							<img
								v-if="isSafePngDataUri(el.preview_png_base64)"
								:src="el.preview_png_base64"
								alt="Etiket görseli"
								class="zd-el-img"
								draggable="false"
							/>
							<div v-else class="zd-image-placeholder">
								<svg viewBox="0 0 20 20" width="20" height="20" fill="none" stroke="currentColor" stroke-width="1.5" aria-hidden="true">
									<rect x="3" y="4" width="14" height="12" rx="1.5" />
									<circle cx="7.5" cy="8.5" r="1.4" />
									<path d="M3.5 14l4-3.5 3 2.5 2.5-2 3.5 3" stroke-linecap="round" stroke-linejoin="round" />
								</svg>
								<span>Görsel (GFA)</span>
							</div>
						</div>

						<!-- Reverse print badge -->
						<span v-if="el.reverse" class="zd-reverse-badge" title="Ters baskı (^FR)">^FR</span>

						<!-- 8 resize handles for selected element -->
						<template v-if="el.id === selectedId">
							<button
								v-for="handle in RESIZE_HANDLES"
								:key="handle"
								type="button"
								class="zd-resize-handle"
								:class="`zd-handle-${handle}`"
								:aria-label="`Boyutlandır ${handle}`"
								@pointerdown="startResize($event, el, handle)"
							/>
						</template>
					</div>

					<!-- Empty canvas hint -->
					<div v-if="elements.length === 0" class="zd-empty-canvas-hint">
						Sol panelden öğe veya veri alanı sürükleyip buraya bırakın.
					</div>
					</div>
					</div>
				</div>
			</div>
		</div>
	</div>
</template>

<style scoped>
.zd-design-pane {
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

.zd-canvas-scroll {
	flex: 1;
	min-height: 0;
	overflow: auto;
	background: var(--bg-color, #eef0f3);
}

.zd-ruler-grid {
	display: grid;
	width: max-content;
	min-width: 100%;
	min-height: 100%;
}

.zd-ruler-corner {
	position: sticky;
	top: 0;
	left: 0;
	z-index: 6;
	display: flex;
	align-items: center;
	justify-content: center;
	font-size: 9px;
	font-weight: 600;
	color: var(--text-muted, #687178);
	background: var(--card-bg, #ffffff);
	border-right: 1px solid var(--border-color, #d1d8dd);
	border-bottom: 1px solid var(--border-color, #d1d8dd);
}

.zd-ruler {
	position: sticky;
	background: var(--card-bg, #ffffff);
	overflow: hidden;
	pointer-events: none;
	z-index: 5;
}

.zd-ruler-top {
	top: 0;
	border-bottom: 1px solid var(--border-color, #d1d8dd);
}

.zd-ruler-left {
	left: 0;
	border-right: 1px solid var(--border-color, #d1d8dd);
}

.zd-tick-x {
	position: absolute;
	bottom: 0;
	width: 1px;
	background: var(--border-color, #9aa5b1);
}

.zd-tick-x.zd-tick-minor {
	height: 5px;
	opacity: 0.6;
}

.zd-tick-x.zd-tick-medium {
	height: 9px;
}

.zd-tick-x.zd-tick-major {
	height: 14px;
	background: var(--text-muted, #687178);
}

.zd-tick-label-x {
	position: absolute;
	top: -11px;
	left: 2px;
	font-size: 8.5px;
	line-height: 1;
	color: var(--text-muted, #687178);
	white-space: nowrap;
}

.zd-tick-y {
	position: absolute;
	right: 0;
	height: 1px;
	background: var(--border-color, #9aa5b1);
}

.zd-tick-y.zd-tick-minor {
	width: 4px;
	opacity: 0.6;
}

.zd-tick-y.zd-tick-medium {
	width: 6px;
}

.zd-tick-y.zd-tick-major {
	width: 9px;
	background: var(--text-muted, #687178);
}

.zd-tick-label-y {
	position: absolute;
	right: 11px;
	top: 2px;
	font-size: 8.5px;
	line-height: 1;
	color: var(--text-muted, #687178);
	white-space: nowrap;
}

.zd-canvas-cell {
	position: relative;
}

.zd-label-surface {
	position: relative;
	background-color: #ffffff;
	border-right: 1px solid #b8c2cc;
	border-bottom: 1px solid #b8c2cc;
	box-shadow: 0 3px 12px rgba(15, 23, 42, 0.08);
	user-select: none;
	overflow: visible;
}

.zd-label-surface.is-drag-over {
	border-color: var(--primary, #2490ef);
	box-shadow: 0 0 0 2px rgba(36, 144, 239, 0.25);
}

.zd-guide {
	position: absolute;
	pointer-events: none;
	z-index: 999;
}

.zd-guide-v {
	top: 0;
	bottom: 0;
	width: 0;
	border-left: 1px dashed var(--primary, #2490ef);
}

.zd-guide-h {
	left: 0;
	right: 0;
	height: 0;
	border-top: 1px dashed var(--primary, #2490ef);
}

.zd-el {
	position: absolute;
	box-sizing: border-box;
	cursor: move;
	touch-action: none;
	outline: 1px dashed rgba(100, 116, 139, 0.45);
	outline-offset: -1px;
}

.zd-el:hover {
	outline: 1px solid rgba(36, 144, 239, 0.7);
}

.zd-el.is-selected {
	outline: 2px solid var(--primary, #2490ef);
	outline-offset: -1px;
}

.zd-el-line,
.zd-el-box {
	outline: none;
}

.zd-el-line:hover,
.zd-el-box:hover {
	outline: 1px dashed rgba(36, 144, 239, 0.65);
}

.zd-el-line.is-selected,
.zd-el-box.is-selected {
	outline: 2px solid var(--primary, #2490ef);
	outline-offset: 1px;
}

.zd-el-text-body {
	width: 100%;
	height: 100%;
	display: flex;
	flex-direction: column;
	overflow: hidden;
	line-height: 1.12;
	padding: 1px 2px;
	color: #111827;
}

.zd-el-text-inner {
	width: 100%;
	overflow: hidden;
	white-space: pre-wrap;
	word-break: break-word;
}

.zd-el-text-body.is-reverse-text {
	background: #111827;
	color: #ffffff;
}

.zd-token-badge {
	display: inline-block;
	padding: 0 3px;
	border-radius: 3px;
	background: rgba(36, 144, 239, 0.14);
	color: #0b5cad;
	font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
	font-size: 0.85em;
	border: 1px solid rgba(36, 144, 239, 0.35);
}

.is-reverse-text .zd-token-badge {
	background: rgba(255, 255, 255, 0.18);
	color: #ffffff;
	border-color: rgba(255, 255, 255, 0.45);
}

.zd-empty-label {
	color: #9ca3af;
	font-style: italic;
}

.zd-el-bc1d-body {
	position: relative;
	width: 100%;
	height: 100%;
	background: rgba(248, 250, 252, 0.9);
	overflow: hidden;
}

.zd-bc1d-schematic {
	width: 100%;
	height: 100%;
	fill: #1f2937;
	opacity: 0.32;
}

.zd-bc-overlay {
	position: absolute;
	inset: 0;
	display: flex;
	flex-direction: column;
	align-items: center;
	justify-content: center;
	gap: 2px;
	padding: 2px 4px;
	overflow: hidden;
}

.zd-sym-chip {
	display: inline-block;
	padding: 0 4px;
	font-size: 9px;
	font-weight: 700;
	line-height: 1.4;
	border-radius: 3px;
	background: #1f2937;
	color: #ffffff;
	letter-spacing: 0.03em;
}

.zd-bc-content {
	max-width: 100%;
	overflow: hidden;
	text-overflow: ellipsis;
	white-space: nowrap;
	font-size: 9.5px;
	font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
	background: rgba(255, 255, 255, 0.9);
	color: #111827;
	padding: 0 3px;
	border-radius: 2px;
}

.zd-el-bc2d-body {
	position: relative;
	width: 100%;
	height: 100%;
	display: flex;
	align-items: center;
	justify-content: center;
	background: rgba(248, 250, 252, 0.92);
	overflow: hidden;
}

.zd-bc2d-schematic {
	width: 82%;
	height: 82%;
	color: #1f2937;
	opacity: 0.45;
}

.zd-bc2d-caption {
	position: absolute;
	bottom: 2px;
	right: 2px;
}

.zd-el-shape-body {
	width: 100%;
	height: 100%;
	box-sizing: border-box;
}

.zd-el-image-body {
	width: 100%;
	height: 100%;
	overflow: hidden;
}

.zd-el-img {
	width: 100%;
	height: 100%;
	object-fit: fill;
	image-rendering: pixelated;
	display: block;
}

.zd-image-placeholder {
	width: 100%;
	height: 100%;
	display: flex;
	flex-direction: column;
	align-items: center;
	justify-content: center;
	gap: 3px;
	background: #f3f4f6;
	color: #6b7280;
	font-size: 10px;
	text-align: center;
	padding: 2px;
}

.zd-reverse-badge {
	position: absolute;
	top: -1px;
	right: -1px;
	padding: 0 3px;
	font-size: 8px;
	font-weight: 700;
	line-height: 1.3;
	border-radius: 2px;
	background: #dc2626;
	color: #ffffff;
	pointer-events: none;
}

.zd-label-sizer {
	position: relative;
	flex-shrink: 0;
}

.zd-resize-handle {
	position: absolute;
	width: 8px;
	height: 8px;
	padding: 0;
	border: 1px solid #ffffff;
	border-radius: 2px;
	background: var(--primary, #2490ef);
	z-index: 10;
	box-shadow: 0 0 0 1px rgba(15, 23, 42, 0.2);
	transform: scale(calc(1 / var(--zd-zoom, 1)));
	transform-origin: center center;
}

.zd-handle-nw {
	top: -4px;
	left: -4px;
	cursor: nwse-resize;
}

.zd-handle-n {
	top: -4px;
	left: calc(50% - 4px);
	cursor: ns-resize;
}

.zd-handle-ne {
	top: -4px;
	right: -4px;
	cursor: nesw-resize;
}

.zd-handle-e {
	top: calc(50% - 4px);
	right: -4px;
	cursor: ew-resize;
}

.zd-handle-se {
	bottom: -4px;
	right: -4px;
	cursor: nwse-resize;
}

.zd-handle-s {
	bottom: -4px;
	left: calc(50% - 4px);
	cursor: ns-resize;
}

.zd-handle-sw {
	bottom: -4px;
	left: -4px;
	cursor: nesw-resize;
}

.zd-handle-w {
	top: calc(50% - 4px);
	left: -4px;
	cursor: ew-resize;
}

.zd-empty-canvas-hint {
	position: absolute;
	inset: 0;
	display: flex;
	align-items: center;
	justify-content: center;
	padding: 16px;
	text-align: center;
	font-size: 12px;
	color: var(--text-muted, #687178);
	pointer-events: none;
}
</style>
