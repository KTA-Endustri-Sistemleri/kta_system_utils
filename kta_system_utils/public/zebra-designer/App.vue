<script setup>
import { onBeforeUnmount, onMounted, provide, reactive, ref, watch } from "vue";
import { useDesignerState } from "./composables/useDesignerState.js";
import TopToolbar from "./components/TopToolbar.vue";
import LeftSidebar from "./components/LeftSidebar.vue";
import DesignCanvas from "./components/DesignCanvas.vue";
import LivePreviewCanvas from "./components/LivePreviewCanvas.vue";
import PropertiesPanel from "./components/PropertiesPanel.vue";

const props = defineProps({
	initialTemplateName: {
		type: String,
		default: "",
	},
	onTemplateChange: {
		type: Function,
		default: null,
	},
	onRegisterController: {
		type: Function,
		default: null,
	},
});

const state = useDesignerState();
provide("designerState", state);

const isPageActive = ref(true);
let globalListenersAttached = false;

const statusMessage = ref("");
const schemasByDoctype = reactive({});
const clipboardElement = ref(null);
let clipboardPasteCount = 0;

function notify(message, indicator = "blue") {
	if (typeof window.frappe?.show_alert === "function") {
		window.frappe.show_alert({ message, indicator });
	}
	statusMessage.value = message;
}

function getStaggeredPosition() {
	const count = state.layout.value?.elements?.length || 0;
	const offset = (count % 6) * 3;
	return { x: 5 + offset, y: 5 + offset };
}

function syncTemplateRoute(name) {
	const normalized = typeof name === "string" ? name.trim() : "";
	props.onTemplateChange?.(normalized);
	if (typeof window.history?.replaceState === "function") {
		const url = normalized
			? `/app/kta_zebra_designer?template=${encodeURIComponent(normalized)}`
			: "/app/kta_zebra_designer";
		window.history.replaceState(null, "", url);
	}
}

async function maybeRefreshPreview(docnameOverride, rowIndexOverride) {
	const ds = state.dataSources.value || {};
	const primary = ds.primary_doctype || "";
	const docname = docnameOverride !== undefined ? docnameOverride : state.previewDocname.value;
	if (primary && !docname) {
		return;
	}
	if (ds.child_table?.enabled && !ds.child_table?.fieldname) {
		return;
	}
	try {
		await state.fetchPreviewData(docnameOverride, rowIndexOverride);
	} catch (err) {
		notify(err?.message || "Önizleme verisi alınamadı.", "orange");
	}
}

async function handleOpenTemplate(name) {
	if (!name) return false;
	if (state.dirty.value && !window.confirm("Kaydedilmemiş değişiklikler kaybolacak. Devam edilsin mi?")) {
		return false;
	}
	try {
		await state.loadTemplate(name);
		syncTemplateRoute(name);
		await maybeRefreshPreview();
		return true;
	} catch (err) {
		notify(err?.message || "Şablon yüklenemedi.", "red");
		return false;
	}
}

function handleCreateTemplate(payload) {
	state.createNewTemplate(payload.name, {
		label_width_mm: payload.label_width_mm,
		label_height_mm: payload.label_height_mm,
		dpi: payload.dpi,
		primary_doctype: payload.primary_doctype,
	});
	props.onTemplateChange?.(payload.name);
	notify(`'${payload.name}' oluşturuldu. Kaydetmeyi unutmayın.`, "blue");
}

async function handleSave() {
	if (!state.templateName.value) {
		notify("Önce 'Yeni Şablon' ile bir şablon adı belirleyin veya mevcut şablon seçin.", "orange");
		return;
	}
	try {
		const res = await state.saveTemplate();
		const savedName = res?.name || state.templateName.value;
		syncTemplateRoute(savedName);
		notify(`'${savedName}' kaydedildi.`, "green");
	} catch (err) {
		notify(err?.message || "Şablon kaydedilemedi.", "red");
	}
}

async function handleTestPrint() {
	if (!state.selectedPrinter.value) {
		notify("Lütfen önce bir yazıcı seçin.", "orange");
		return;
	}
	try {
		const res = await state.testPrint();
		if (res?.status === "error") {
			notify(res.message || "Test baskı başarısız oldu.", "red");
		} else {
			notify(`Test baskı '${state.selectedPrinter.value}' yazıcısına gönderildi.`, "green");
		}
	} catch (err) {
		notify(err?.message || "Test baskı gönderilemedi.", "red");
	}
}

function handleAddElement({ type, symbology }) {
	const pos = getStaggeredPosition();
	const overrides = { ...pos };
	if (type === "barcode_1d" || type === "barcode_2d") {
		if (symbology) {
			overrides.symbology = symbology;
		}
	}
	state.addElement(type, overrides);
}

function handleQuickAddBinding({ binding, suggestedType }) {
	const pos = getStaggeredPosition();
	const type = suggestedType === "barcode_1d" ? "barcode_1d" : "text";
	state.addElement(type, {
		...pos,
		content: binding,
	});
}

function handleSchemaLoaded({ doctype, schema }) {
	if (doctype && schema) {
		schemasByDoctype[doctype] = schema;
	}
}

function handleDataSourcesChanged() {
	maybeRefreshPreview();
}

function isDesignerRouteActive() {
	if (typeof window.frappe?.get_route !== "function") {
		return true;
	}
	const route = window.frappe.get_route();
	const head = Array.isArray(route) ? route[0] : "";
	return head === "kta-zebra-designer" || head === "kta_zebra_designer";
}

function isModalOpen() {
	if (typeof document === "undefined") {
		return false;
	}
	return Boolean(document.querySelector(".modal.show, .modal.in, .zd-modal-backdrop"));
}

function attachGlobalListeners() {
	if (globalListenersAttached) return;
	window.addEventListener("keydown", handleKeydown);
	window.addEventListener("beforeunload", handleBeforeUnload);
	globalListenersAttached = true;
}

function detachGlobalListeners() {
	if (!globalListenersAttached) return;
	window.removeEventListener("keydown", handleKeydown);
	window.removeEventListener("beforeunload", handleBeforeUnload);
	globalListenersAttached = false;
}

function setActive(active) {
	const next = Boolean(active);
	isPageActive.value = next;
	if (next) {
		attachGlobalListeners();
	} else {
		detachGlobalListeners();
	}
}

function handleKeydown(event) {
	if (!isPageActive.value || !isDesignerRouteActive() || isModalOpen()) {
		return;
	}
	const target = event.target;
	const tag = target?.tagName || "";
	if (["INPUT", "TEXTAREA", "SELECT"].includes(tag) || target?.isContentEditable) {
		return;
	}

	const mod = event.ctrlKey || event.metaKey;
	if (mod && event.key.toLowerCase() === "s") {
		event.preventDefault();
		handleSave();
		return;
	}
	if (mod && event.key.toLowerCase() === "z") {
		event.preventDefault();
		if (event.shiftKey) {
			state.redo();
		} else {
			state.undo();
		}
		return;
	}
	if (mod && event.key.toLowerCase() === "y") {
		event.preventDefault();
		state.redo();
		return;
	}
	if (mod && event.key.toLowerCase() === "c" && state.selectedElement.value) {
		const selectionText = typeof window.getSelection === "function" ? String(window.getSelection() || "") : "";
		if (selectionText) {
			return;
		}
		event.preventDefault();
		clipboardElement.value = JSON.parse(JSON.stringify(state.selectedElement.value));
		clipboardPasteCount = 0;
		notify("Öğe kopyalandı.", "blue");
		return;
	}
	if (mod && event.key.toLowerCase() === "v" && clipboardElement.value) {
		event.preventDefault();
		clipboardPasteCount += 1;
		const offset = clipboardPasteCount * 2;
		const copy = JSON.parse(JSON.stringify(clipboardElement.value));
		delete copy.id;
		copy.x = Math.round((Number(copy.x || 0) + offset) * 100) / 100;
		copy.y = Math.round((Number(copy.y || 0) + offset) * 100) / 100;
		state.addElement(copy);
		return;
	}
	if ((event.key === "Delete" || event.key === "Backspace") && state.selectedId.value) {
		event.preventDefault();
		state.deleteSelected();
		return;
	}

	const step = event.shiftKey ? 2 : 0.5;
	if (event.key === "ArrowLeft" && state.selectedId.value) {
		event.preventDefault();
		state.nudgeSelected(-step, 0);
	} else if (event.key === "ArrowRight" && state.selectedId.value) {
		event.preventDefault();
		state.nudgeSelected(step, 0);
	} else if (event.key === "ArrowUp" && state.selectedId.value) {
		event.preventDefault();
		state.nudgeSelected(0, -step);
	} else if (event.key === "ArrowDown" && state.selectedId.value) {
		event.preventDefault();
		state.nudgeSelected(0, step);
	}
}

function handleBeforeUnload(event) {
	if (!state.dirty.value) return;
	event.preventDefault();
	event.returnValue = "";
}

async function initDesigner() {
	try {
		await state.loadResources();
	} catch (err) {
		notify(err?.message || "Tasarımcı kaynakları yüklenemedi.", "red");
	}
	if (props.initialTemplateName) {
		try {
			await state.loadTemplate(props.initialTemplateName);
			await maybeRefreshPreview();
		} catch (err) {
			notify(err?.message || "Şablon yüklenemedi.", "red");
		}
	}
}

watch(
	() => props.initialTemplateName,
	async (nextName, prevName) => {
		if (nextName && nextName !== prevName) {
			await handleOpenTemplate(nextName);
		}
	}
);

onMounted(() => {
	props.onRegisterController?.({
		setActive,
		isDirty: () => Boolean(state.dirty.value),
		isNew: () => Boolean(state.isNew.value),
		getTemplateName: () => state.templateName.value || "",
	});
	if (isPageActive.value) {
		attachGlobalListeners();
	}
	initDesigner();
});

onBeforeUnmount(() => {
	detachGlobalListeners();
	props.onRegisterController?.(null);
});
</script>

<template>
	<div class="zd-app">
		<TopToolbar
			:state="state"
			@open-template="handleOpenTemplate"
			@create-template="handleCreateTemplate"
			@save="handleSave"
			@test-print="handleTestPrint"
			@fetch-preview="maybeRefreshPreview($event.docname, $event.rowIndex)"
		/>

		<div class="zd-workspace">
			<LeftSidebar
				:state="state"
				@add-element="handleAddElement"
				@quick-add-binding="handleQuickAddBinding"
				@schema-loaded="handleSchemaLoaded"
				@data-sources-changed="handleDataSourcesChanged"
			/>

			<main class="zd-center" :class="`zd-mode-${state.viewMode.value}`">
				<section
					v-show="state.viewMode.value === 'split' || state.viewMode.value === 'design'"
					class="zd-pane"
					data-slot="design-canvas"
				>
					<DesignCanvas :state="state" />
				</section>

				<section
					v-show="state.viewMode.value === 'split' || state.viewMode.value === 'preview'"
					class="zd-pane"
					data-slot="live-preview-canvas"
				>
					<LivePreviewCanvas :state="state" />
				</section>
			</main>

			<div class="zd-inspector-slot" data-slot="properties-panel">
				<PropertiesPanel
					:state="state"
					:schemas="schemasByDoctype"
					:status-message="statusMessage"
				/>
			</div>
		</div>
	</div>
</template>

<style scoped>
.zd-app {
	display: flex;
	flex-direction: column;
	width: 100%;
	height: calc(100vh - var(--navbar-height, 60px));
	min-height: 540px;
	background: var(--bg-color, #f4f5f6);
	color: var(--text-color, #1f272e);
	overflow: hidden;
}

.zd-workspace {
	flex: 1;
	min-height: 0;
	display: flex;
	overflow: hidden;
}

.zd-center {
	flex: 1;
	min-width: 0;
	min-height: 0;
	display: flex;
	gap: 1px;
	background: var(--border-color, #d1d8dd);
	overflow: hidden;
}

.zd-center.zd-mode-split .zd-pane {
	flex: 1 1 50%;
}

.zd-center.zd-mode-design .zd-pane,
.zd-center.zd-mode-preview .zd-pane {
	flex: 1 1 100%;
}

.zd-pane {
	display: flex;
	flex-direction: column;
	min-width: 0;
	min-height: 0;
	background: var(--bg-color, #f4f5f6);
	overflow: hidden;
}

.zd-inspector-slot {
	display: flex;
	min-height: 0;
	flex-shrink: 0;
}
</style>
