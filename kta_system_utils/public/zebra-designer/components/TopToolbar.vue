<script setup>
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue";

const props = defineProps({
	state: {
		type: Object,
		required: true,
	},
});

const emit = defineEmits([
	"open-template",
	"create-template",
	"save",
	"test-print",
	"fetch-preview",
]);

const ZOOM_OPTIONS = [0.5, 0.75, 1, 1.25, 1.5, 2, 2.5, 3];
const VIEW_MODES = [
	{ id: "split", label: "Yan Yana" },
	{ id: "design", label: "Tasarım" },
	{ id: "preview", label: "Önizleme" },
];

// New template modal state
const showNewModal = ref(false);
const newForm = ref({
	name: "",
	primary_doctype: "",
	label_width_mm: 100,
	label_height_mm: 50,
	dpi: 203,
});
const newFormError = ref("");
const newDoctypeOptions = ref([]);
const showNewDoctypeList = ref(false);
let newDtTimer = null;

// Preview record search state
const previewQuery = ref("");
const previewOptions = ref([]);
const showPreviewDropdown = ref(false);
const previewWrapRef = ref(null);
const newDtWrapRef = ref(null);
let previewSearchTimer = null;

const primaryDoctype = computed(() => props.state.dataSources.value?.primary_doctype || "");
const childTableEnabled = computed(() => Boolean(props.state.dataSources.value?.child_table?.enabled));
const currentZoom = computed(() => Number(props.state.zoom.value || 1));
const templateOptions = computed(() => props.state.templates.value || []);
const isCurrentInList = computed(() => {
	const name = props.state.templateName.value;
	if (!name) return false;
	return templateOptions.value.some((t) => t.name === name);
});

watch(
	() => props.state.previewDocname.value,
	(val) => {
		previewQuery.value = val || "";
	},
	{ immediate: true }
);

function handleBackToList() {
	if (typeof window.frappe?.set_route === "function") {
		window.frappe.set_route("List", "KTA Zebra Templates");
	} else {
		window.location.href = "/app/kta-zebra-templates";
	}
}

function handleTemplateSelect(event) {
	const selectEl = event.target;
	const nextName = selectEl.value;
	if (!nextName) return;
	// Revert immediately so canceling dirty confirm or a failed load never leaves a stale selection.
	selectEl.value = props.state.templateName.value || "";
	emit("open-template", nextName);
}

function openNewModal() {
	newForm.value = {
		name: "",
		primary_doctype: "",
		label_width_mm: Number(props.state.meta.value.label_width_mm || 100),
		label_height_mm: Number(props.state.meta.value.label_height_mm || 50),
		dpi: Number(props.state.meta.value.dpi || 203),
	};
	newFormError.value = "";
	newDoctypeOptions.value = [];
	showNewDoctypeList.value = false;
	showNewModal.value = true;
}

function closeNewModal() {
	showNewModal.value = false;
	showNewDoctypeList.value = false;
}

async function searchLinks(doctype, txt) {
	if (typeof window.frappe?.call !== "function") {
		return [];
	}
	try {
		const res = await window.frappe.call({
			method: "frappe.desk.search.search_link",
			args: {
				doctype,
				txt: txt || "",
				page_length: 10,
			},
		});
		const rows = Array.isArray(res?.results)
			? res.results
			: Array.isArray(res?.message)
				? res.message
				: [];
		return rows.map((row) => ({
			value: row.value || row.name || "",
			description: row.description || "",
		})).filter((item) => item.value);
	} catch {
		return [];
	}
}

function onNewDoctypeInput(event) {
	const txt = event.target.value;
	newForm.value.primary_doctype = txt;
	clearTimeout(newDtTimer);
	newDtTimer = setTimeout(async () => {
		newDoctypeOptions.value = await searchLinks("DocType", txt);
		showNewDoctypeList.value = newDoctypeOptions.value.length > 0;
	}, 220);
}

async function onNewDoctypeFocus() {
	newDoctypeOptions.value = await searchLinks("DocType", newForm.value.primary_doctype);
	showNewDoctypeList.value = newDoctypeOptions.value.length > 0;
}

function selectNewDoctype(value) {
	newForm.value.primary_doctype = value;
	showNewDoctypeList.value = false;
}

function submitNewTemplate() {
	const name = String(newForm.value.name || "").trim();
	const width = Number(newForm.value.label_width_mm);
	const height = Number(newForm.value.label_height_mm);
	const dpi = Number(newForm.value.dpi);

	if (!name) {
		newFormError.value = "Şablon adı zorunludur.";
		return;
	}
	if (!Number.isFinite(width) || width <= 0 || !Number.isFinite(height) || height <= 0) {
		newFormError.value = "Genişlik ve yükseklik 0'dan büyük olmalıdır.";
		return;
	}
	if (dpi !== 203 && dpi !== 300) {
		newFormError.value = "DPI değeri 203 veya 300 olmalıdır.";
		return;
	}

	emit("create-template", {
		name,
		primary_doctype: String(newForm.value.primary_doctype || "").trim(),
		label_width_mm: width,
		label_height_mm: height,
		dpi,
	});
	closeNewModal();
}

function updateDimension(key, rawValue) {
	const num = Number(rawValue);
	if (!Number.isFinite(num) || num <= 0) return;
	props.state.meta.value = {
		...props.state.meta.value,
		[key]: Math.round(num * 100) / 100,
	};
	props.state.dirty.value = true;
	props.state.pushHistory();
}

function updateDpi(rawValue) {
	const dpi = Number(rawValue) === 300 ? 300 : 203;
	props.state.meta.value = {
		...props.state.meta.value,
		dpi,
	};
	props.state.dirty.value = true;
	props.state.pushHistory();
}

function onPreviewInput(event) {
	previewQuery.value = event.target.value;
	if (!primaryDoctype.value) return;
	clearTimeout(previewSearchTimer);
	previewSearchTimer = setTimeout(async () => {
		previewOptions.value = await searchLinks(primaryDoctype.value, previewQuery.value);
		showPreviewDropdown.value = previewOptions.value.length > 0;
	}, 220);
}

async function onPreviewFocus() {
	if (!primaryDoctype.value) return;
	previewOptions.value = await searchLinks(primaryDoctype.value, previewQuery.value);
	showPreviewDropdown.value = previewOptions.value.length > 0;
}

function selectPreviewDoc(docname) {
	previewQuery.value = docname;
	showPreviewDropdown.value = false;
	emit("fetch-preview", { docname, rowIndex: 0 });
}

function applyPreviewDocFromInput() {
	const docname = previewQuery.value.trim();
	showPreviewDropdown.value = false;
	if (!docname) return;
	emit("fetch-preview", { docname, rowIndex: 0 });
}

function clearPreviewDoc() {
	previewQuery.value = "";
	previewOptions.value = [];
	showPreviewDropdown.value = false;
	props.state.previewDocname.value = "";
	props.state.previewContext.value = {};
	props.state.previewRowIndex.value = 0;
	props.state.previewRowCount.value = 1;
}

function stepPreviewRow(delta) {
	const count = Math.max(1, Number(props.state.previewRowCount.value || 1));
	const next = Math.max(0, Math.min(count - 1, Number(props.state.previewRowIndex.value || 0) + delta));
	if (next === props.state.previewRowIndex.value) return;
	emit("fetch-preview", { docname: props.state.previewDocname.value, rowIndex: next });
}

function setZoom(val) {
	const clamped = Math.max(0.5, Math.min(3, Math.round(Number(val) * 100) / 100));
	props.state.zoom.value = clamped;
}

function stepZoom(dir) {
	const idx = ZOOM_OPTIONS.findIndex((z) => z >= currentZoom.value);
	if (dir > 0) {
		const next = idx === -1 ? ZOOM_OPTIONS[ZOOM_OPTIONS.length - 1] : ZOOM_OPTIONS[Math.min(ZOOM_OPTIONS.length - 1, ZOOM_OPTIONS[idx] === currentZoom.value ? idx + 1 : idx)];
		setZoom(next);
	} else {
		const baseIdx = idx === -1 ? ZOOM_OPTIONS.length - 1 : idx;
		const next = ZOOM_OPTIONS[Math.max(0, baseIdx - 1)];
		setZoom(next);
	}
}

function handleDocumentClick(event) {
	if (previewWrapRef.value && !previewWrapRef.value.contains(event.target)) {
		showPreviewDropdown.value = false;
	}
	if (newDtWrapRef.value && !newDtWrapRef.value.contains(event.target)) {
		showNewDoctypeList.value = false;
	}
}

onMounted(() => {
	document.addEventListener("click", handleDocumentClick);
});

onBeforeUnmount(() => {
	document.removeEventListener("click", handleDocumentClick);
	clearTimeout(previewSearchTimer);
	clearTimeout(newDtTimer);
});
</script>

<template>
	<header class="zd-toolbar">
		<!-- Row 1: Navigation, Template, Dimensions, Actions -->
		<div class="zd-toolbar-row zd-toolbar-row-top">
			<div class="zd-group">
				<button
					type="button"
					class="zd-btn zd-btn-ghost zd-btn-icon-text"
					title="KTA Zebra Templates listesine dön"
					@click="handleBackToList"
				>
					<svg viewBox="0 0 16 16" width="14" height="14" fill="none" stroke="currentColor" stroke-width="1.6">
						<path d="M10 3L5 8l5 5" stroke-linecap="round" stroke-linejoin="round" />
					</svg>
					<span>Şablonlar</span>
				</button>

				<span class="zd-divider" />

				<div class="zd-template-picker">
					<select
						class="zd-select zd-select-template"
						:value="state.templateName.value"
						aria-label="Şablon seç"
						@change="handleTemplateSelect"
					>
						<option value="" disabled>Şablon seçin...</option>
						<option v-if="state.templateName.value && !isCurrentInList" :value="state.templateName.value">
							{{ state.templateName.value }} (Yeni)
						</option>
						<option v-for="tpl in templateOptions" :key="tpl.name" :value="tpl.name">
							{{ tpl.name }}
						</option>
					</select>
					<span
						v-if="state.dirty.value"
						class="zd-dirty-dot"
						title="Kaydedilmemiş değişiklikler var"
					/>
				</div>

				<button type="button" class="zd-btn" @click="openNewModal">
					+ Yeni Şablon
				</button>
			</div>

			<div class="zd-group zd-group-dims">
				<label class="zd-inline-field" title="Etiket genişliği (mm)">
					<span>G</span>
					<input
						type="number"
						class="zd-input zd-input-num"
						min="5"
						max="300"
						step="0.5"
						:value="state.meta.value.label_width_mm"
						@change="updateDimension('label_width_mm', $event.target.value)"
					/>
				</label>
				<span class="zd-dim-sep">×</span>
				<label class="zd-inline-field" title="Etiket yüksekliği (mm)">
					<span>Y</span>
					<input
						type="number"
						class="zd-input zd-input-num"
						min="5"
						max="400"
						step="0.5"
						:value="state.meta.value.label_height_mm"
						@change="updateDimension('label_height_mm', $event.target.value)"
					/>
					<span class="zd-unit">mm</span>
				</label>
				<select
					class="zd-select zd-select-dpi"
					:value="state.meta.value.dpi"
					aria-label="DPI"
					@change="updateDpi($event.target.value)"
				>
					<option :value="203">203 DPI</option>
					<option :value="300">300 DPI</option>
				</select>
			</div>

			<div class="zd-group zd-group-actions">
				<select
					class="zd-select zd-select-printer"
					:value="state.selectedPrinter.value"
					aria-label="Yazıcı seç"
					@change="state.selectedPrinter.value = $event.target.value"
				>
					<option value="">Yazıcı seçin...</option>
					<option v-for="printer in state.printers.value" :key="printer.name" :value="printer.name">
						{{ printer.name }}
					</option>
				</select>
				<button
					type="button"
					class="zd-btn"
					:disabled="state.printing.value || !state.selectedPrinter.value"
					@click="emit('test-print')"
				>
					{{ state.printing.value ? "Basılıyor..." : "Test Bas" }}
				</button>
				<button
					type="button"
					class="zd-btn zd-btn-primary"
					:disabled="state.saving.value"
					@click="emit('save')"
				>
					{{ state.saving.value ? "Kaydediliyor..." : "Kaydet" }}
				</button>
			</div>
		</div>

		<!-- Row 2: Live Preview Selector, View Mode, Grid/Snap/Zoom, Undo/Redo -->
		<div class="zd-toolbar-row zd-toolbar-row-bottom">
			<div class="zd-group zd-group-preview">
				<template v-if="primaryDoctype">
					<span class="zd-preview-badge" :title="`Ana DocType: ${primaryDoctype}`">
						{{ primaryDoctype }}
					</span>
					<div ref="previewWrapRef" class="zd-search-wrap">
						<input
							type="text"
							class="zd-input zd-input-preview"
							:value="previewQuery"
							placeholder="Önizleme kaydı ara..."
							@input="onPreviewInput"
							@focus="onPreviewFocus"
							@keydown.enter.prevent="applyPreviewDocFromInput"
						/>
						<button
							v-if="previewQuery"
							type="button"
							class="zd-clear-btn"
							title="Temizle"
							@click="clearPreviewDoc"
						>
							×
						</button>
						<div v-if="showPreviewDropdown" class="zd-dropdown">
							<button
								v-for="opt in previewOptions"
								:key="opt.value"
								type="button"
								class="zd-dropdown-item"
								@click="selectPreviewDoc(opt.value)"
							>
								<span class="zd-dropdown-val">{{ opt.value }}</span>
								<span v-if="opt.description" class="zd-dropdown-desc">{{ opt.description }}</span>
							</button>
						</div>
					</div>
					<button
						type="button"
						class="zd-btn zd-btn-sm"
						:disabled="!previewQuery.trim()"
						@click="applyPreviewDocFromInput"
					>
						Getir
					</button>
					<div v-if="childTableEnabled" class="zd-pager">
						<button
							type="button"
							class="zd-btn zd-btn-sm zd-btn-square"
							:disabled="state.previewRowIndex.value <= 0"
							title="Önceki satır"
							@click="stepPreviewRow(-1)"
						>
							◀
						</button>
						<span class="zd-pager-text">
							{{ state.previewRowCount.value > 0 ? state.previewRowIndex.value + 1 : 0 }} / {{ state.previewRowCount.value }}
						</span>
						<button
							type="button"
							class="zd-btn zd-btn-sm zd-btn-square"
							:disabled="state.previewRowIndex.value >= state.previewRowCount.value - 1"
							title="Sonraki satır"
							@click="stepPreviewRow(1)"
						>
							▶
						</button>
					</div>
				</template>
				<span v-else class="zd-muted-hint">
					Serbest değişken modu (örnek değerler önizlemede kullanılır)
				</span>
			</div>

			<div class="zd-group">
				<div class="zd-segmented" role="group" aria-label="Görünüm modu">
					<button
						v-for="mode in VIEW_MODES"
						:key="mode.id"
						type="button"
						class="zd-seg-btn"
						:class="{ active: state.viewMode.value === mode.id }"
						@click="state.viewMode.value = mode.id"
					>
						{{ mode.label }}
					</button>
				</div>
			</div>

			<div class="zd-group zd-group-tools">
				<button
					type="button"
					class="zd-btn zd-btn-sm"
					:class="{ active: state.gridEnabled.value }"
					@click="state.gridEnabled.value = !state.gridEnabled.value"
				>
					Izgara
				</button>
				<button
					type="button"
					class="zd-btn zd-btn-sm"
					:class="{ active: state.snapEnabled.value }"
					@click="state.snapEnabled.value = !state.snapEnabled.value"
				>
					Hizala
				</button>

				<div class="zd-zoom-controls">
					<button
						type="button"
						class="zd-btn zd-btn-sm zd-btn-square"
						:disabled="currentZoom <= 0.5"
						title="Uzaklaştır"
						@click="stepZoom(-1)"
					>
						−
					</button>
					<select
						class="zd-select zd-select-zoom"
						:value="currentZoom"
						aria-label="Yakınlaştırma"
						@change="setZoom($event.target.value)"
					>
						<option v-for="z in ZOOM_OPTIONS" :key="z" :value="z">
							%{{ Math.round(z * 100) }}
						</option>
					</select>
					<button
						type="button"
						class="zd-btn zd-btn-sm zd-btn-square"
						:disabled="currentZoom >= 3"
						title="Yakınlaştır"
						@click="stepZoom(1)"
					>
						+
					</button>
				</div>

				<span class="zd-divider" />

				<button
					type="button"
					class="zd-btn zd-btn-sm zd-btn-square"
					:disabled="!state.canUndo.value"
					title="Geri Al (Ctrl+Z)"
					@click="state.undo()"
				>
					<svg viewBox="0 0 16 16" width="14" height="14" fill="none" stroke="currentColor" stroke-width="1.6">
						<path d="M5 4L2 7l3 3" stroke-linecap="round" stroke-linejoin="round" />
						<path d="M2 7h8a4 4 0 1 1 0 8H8" stroke-linecap="round" stroke-linejoin="round" />
					</svg>
				</button>
				<button
					type="button"
					class="zd-btn zd-btn-sm zd-btn-square"
					:disabled="!state.canRedo.value"
					title="Yinele (Ctrl+Y)"
					@click="state.redo()"
				>
					<svg viewBox="0 0 16 16" width="14" height="14" fill="none" stroke="currentColor" stroke-width="1.6">
						<path d="M11 4l3 3-3 3" stroke-linecap="round" stroke-linejoin="round" />
						<path d="M14 7H6a4 4 0 1 0 0 8h2" stroke-linecap="round" stroke-linejoin="round" />
					</svg>
				</button>
			</div>
		</div>

		<!-- New Template Modal -->
		<div v-if="showNewModal" class="zd-modal-backdrop" @click.self="closeNewModal">
			<div class="zd-modal" role="dialog" aria-modal="true" aria-labelledby="zd-new-tpl-title">
				<div class="zd-modal-header">
					<h3 id="zd-new-tpl-title">Yeni Şablon</h3>
					<button type="button" class="zd-clear-btn" @click="closeNewModal">×</button>
				</div>
				<div class="zd-modal-body">
					<label class="zd-field">
						<span>Şablon Adı *</span>
						<input
							v-model="newForm.name"
							type="text"
							class="zd-input"
							placeholder="Örn: Koli Etiketi 100x50"
							@keydown.enter.prevent="submitNewTemplate"
						/>
					</label>

					<div ref="newDtWrapRef" class="zd-field zd-search-wrap">
						<span>Ana DocType (İsteğe bağlı)</span>
						<input
							type="text"
							class="zd-input"
							:value="newForm.primary_doctype"
							placeholder="Örn: Stock Entry, Item, Delivery Note"
							@input="onNewDoctypeInput"
							@focus="onNewDoctypeFocus"
						/>
						<div v-if="showNewDoctypeList" class="zd-dropdown zd-dropdown-modal">
							<button
								v-for="opt in newDoctypeOptions"
								:key="opt.value"
								type="button"
								class="zd-dropdown-item"
								@click="selectNewDoctype(opt.value)"
							>
								<span class="zd-dropdown-val">{{ opt.value }}</span>
								<span v-if="opt.description" class="zd-dropdown-desc">{{ opt.description }}</span>
							</button>
						</div>
					</div>

					<div class="zd-modal-grid">
						<label class="zd-field">
							<span>Genişlik (mm)</span>
							<input v-model.number="newForm.label_width_mm" type="number" min="5" max="300" step="0.5" class="zd-input" />
						</label>
						<label class="zd-field">
							<span>Yükseklik (mm)</span>
							<input v-model.number="newForm.label_height_mm" type="number" min="5" max="400" step="0.5" class="zd-input" />
						</label>
						<label class="zd-field">
							<span>DPI</span>
							<select v-model.number="newForm.dpi" class="zd-select">
								<option :value="203">203 DPI</option>
								<option :value="300">300 DPI</option>
							</select>
						</label>
					</div>

					<p v-if="newFormError" class="zd-error-text">{{ newFormError }}</p>
				</div>
				<div class="zd-modal-footer">
					<button type="button" class="zd-btn" @click="closeNewModal">İptal</button>
					<button type="button" class="zd-btn zd-btn-primary" @click="submitNewTemplate">Oluştur</button>
				</div>
			</div>
		</div>
	</header>
</template>

<style scoped>
.zd-toolbar {
	background: var(--card-bg, #ffffff);
	border-bottom: 1px solid var(--border-color, #d1d8dd);
	color: var(--text-color, #1f272e);
	flex-shrink: 0;
	z-index: 20;
}

.zd-toolbar-row {
	display: flex;
	align-items: center;
	justify-content: space-between;
	gap: 10px;
	padding: 6px 12px;
	flex-wrap: wrap;
}

.zd-toolbar-row-top {
	border-bottom: 1px solid var(--border-color, #e5e7eb);
}

.zd-toolbar-row-bottom {
	background: var(--bg-color, #f4f5f6);
	padding-top: 5px;
	padding-bottom: 5px;
}

.zd-group {
	display: flex;
	align-items: center;
	gap: 6px;
	flex-wrap: wrap;
}

.zd-group-preview {
	flex: 1 1 260px;
	min-width: 0;
}

.zd-divider {
	width: 1px;
	height: 20px;
	background: var(--border-color, #d1d8dd);
	margin: 0 2px;
}

.zd-template-picker {
	display: flex;
	align-items: center;
	gap: 6px;
}

.zd-dirty-dot {
	width: 8px;
	height: 8px;
	border-radius: 50%;
	background: var(--orange-500, #f59e0b);
	display: inline-block;
	flex-shrink: 0;
}

.zd-btn {
	display: inline-flex;
	align-items: center;
	justify-content: center;
	gap: 5px;
	height: 28px;
	padding: 0 10px;
	font-size: 12px;
	font-weight: 500;
	border-radius: 6px;
	border: 1px solid var(--border-color, #d1d8dd);
	background: var(--card-bg, #ffffff);
	color: var(--text-color, #1f272e);
	cursor: pointer;
	white-space: nowrap;
	transition: background-color 0.12s ease, border-color 0.12s ease;
}

.zd-btn:hover:not(:disabled) {
	background: var(--control-bg, #f3f4f6);
}

.zd-btn:disabled {
	opacity: 0.45;
	cursor: not-allowed;
}

.zd-btn.active {
	background: var(--primary, #2490ef);
	border-color: var(--primary, #2490ef);
	color: #ffffff;
}

.zd-btn-primary {
	background: var(--primary, #2490ef);
	border-color: var(--primary, #2490ef);
	color: #ffffff;
}

.zd-btn-primary:hover:not(:disabled) {
	filter: brightness(0.94);
	background: var(--primary, #2490ef);
}

.zd-btn-ghost {
	background: transparent;
	border-color: transparent;
}

.zd-btn-sm {
	height: 26px;
	padding: 0 8px;
	font-size: 11.5px;
}

.zd-btn-square {
	width: 26px;
	padding: 0;
}

.zd-input,
.zd-select {
	height: 28px;
	padding: 0 8px;
	font-size: 12px;
	border-radius: 6px;
	border: 1px solid var(--border-color, #d1d8dd);
	background: var(--control-bg, #f8f9fa);
	color: var(--text-color, #1f272e);
	outline: none;
}

.zd-input:focus,
.zd-select:focus {
	border-color: var(--primary, #2490ef);
	background: var(--card-bg, #ffffff);
}

.zd-select-template {
	min-width: 190px;
	max-width: 260px;
}

.zd-input-num {
	width: 58px;
	text-align: right;
}

.zd-select-dpi {
	width: 82px;
}

.zd-select-printer {
	min-width: 140px;
	max-width: 200px;
}

.zd-select-zoom {
	height: 26px;
	width: 68px;
	padding: 0 4px;
	font-size: 11.5px;
}

.zd-inline-field {
	display: inline-flex;
	align-items: center;
	gap: 4px;
	margin: 0;
	font-size: 11.5px;
	color: var(--text-muted, #687178);
}

.zd-dim-sep,
.zd-unit {
	font-size: 11.5px;
	color: var(--text-muted, #687178);
}

.zd-preview-badge {
	font-size: 11px;
	font-weight: 600;
	padding: 2px 7px;
	border-radius: 4px;
	background: var(--card-bg, #ffffff);
	border: 1px solid var(--border-color, #d1d8dd);
	color: var(--text-color, #1f272e);
	white-space: nowrap;
}

.zd-search-wrap {
	position: relative;
	display: inline-flex;
	align-items: center;
}

.zd-input-preview {
	height: 26px;
	width: 210px;
	padding-right: 22px;
	font-size: 11.5px;
}

.zd-clear-btn {
	background: transparent;
	border: none;
	color: var(--text-muted, #687178);
	cursor: pointer;
	font-size: 15px;
	line-height: 1;
	padding: 0 4px;
}

.zd-search-wrap .zd-clear-btn {
	position: absolute;
	right: 3px;
}

.zd-dropdown {
	position: absolute;
	top: calc(100% + 2px);
	left: 0;
	min-width: 240px;
	max-height: 220px;
	overflow-y: auto;
	background: var(--card-bg, #ffffff);
	border: 1px solid var(--border-color, #d1d8dd);
	border-radius: 6px;
	box-shadow: 0 8px 20px rgba(0, 0, 0, 0.14);
	z-index: 60;
}

.zd-dropdown-modal {
	width: 100%;
	top: calc(100% + 2px);
}

.zd-dropdown-item {
	display: flex;
	flex-direction: column;
	align-items: flex-start;
	width: 100%;
	padding: 6px 10px;
	border: none;
	background: transparent;
	color: var(--text-color, #1f272e);
	text-align: left;
	cursor: pointer;
	font-size: 12px;
}

.zd-dropdown-item:hover {
	background: var(--control-bg, #f3f4f6);
}

.zd-dropdown-desc {
	font-size: 11px;
	color: var(--text-muted, #687178);
	overflow: hidden;
	text-overflow: ellipsis;
	white-space: nowrap;
	max-width: 100%;
}

.zd-pager {
	display: inline-flex;
	align-items: center;
	gap: 4px;
	margin-left: 4px;
}

.zd-pager-text {
	font-size: 11.5px;
	color: var(--text-muted, #687178);
	min-width: 38px;
	text-align: center;
}

.zd-muted-hint {
	font-size: 11.5px;
	color: var(--text-muted, #687178);
}

.zd-segmented {
	display: inline-flex;
	background: var(--card-bg, #ffffff);
	border: 1px solid var(--border-color, #d1d8dd);
	border-radius: 6px;
	overflow: hidden;
}

.zd-seg-btn {
	height: 24px;
	padding: 0 10px;
	border: none;
	border-right: 1px solid var(--border-color, #d1d8dd);
	background: transparent;
	color: var(--text-color, #1f272e);
	font-size: 11.5px;
	font-weight: 500;
	cursor: pointer;
}

.zd-seg-btn:last-child {
	border-right: none;
}

.zd-seg-btn.active {
	background: var(--primary, #2490ef);
	color: #ffffff;
}

.zd-zoom-controls {
	display: inline-flex;
	align-items: center;
	gap: 3px;
}

/* Modal */
.zd-modal-backdrop {
	position: fixed;
	inset: 0;
	background: rgba(0, 0, 0, 0.45);
	display: flex;
	align-items: center;
	justify-content: center;
	z-index: 1050;
	padding: 16px;
}

.zd-modal {
	width: 100%;
	max-width: 440px;
	background: var(--card-bg, #ffffff);
	border: 1px solid var(--border-color, #d1d8dd);
	border-radius: 8px;
	box-shadow: 0 16px 40px rgba(0, 0, 0, 0.22);
	overflow: visible;
}

.zd-modal-header {
	display: flex;
	align-items: center;
	justify-content: space-between;
	padding: 12px 16px;
	border-bottom: 1px solid var(--border-color, #d1d8dd);
}

.zd-modal-header h3 {
	margin: 0;
	font-size: 14px;
	font-weight: 600;
	color: var(--text-color, #1f272e);
}

.zd-modal-body {
	display: flex;
	flex-direction: column;
	gap: 12px;
	padding: 16px;
}

.zd-modal-grid {
	display: grid;
	grid-template-columns: 1fr 1fr 1fr;
	gap: 10px;
}

.zd-field {
	display: flex;
	flex-direction: column;
	gap: 4px;
	margin: 0;
	font-size: 12px;
	color: var(--text-muted, #687178);
}

.zd-field .zd-input,
.zd-field .zd-select {
	width: 100%;
}

.zd-error-text {
	margin: 0;
	font-size: 12px;
	color: var(--red-500, #dc3545);
}

.zd-modal-footer {
	display: flex;
	justify-content: flex-end;
	gap: 8px;
	padding: 10px 16px;
	border-top: 1px solid var(--border-color, #d1d8dd);
}
</style>
