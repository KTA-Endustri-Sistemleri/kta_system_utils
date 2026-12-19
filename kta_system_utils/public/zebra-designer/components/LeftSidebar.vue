<script setup>
import { ref } from "vue";
import DataSourcePanel from "./DataSourcePanel.vue";

defineProps({
	state: {
		type: Object,
		required: true,
	},
});

const emit = defineEmits([
	"add-element",
	"quick-add-binding",
	"schema-loaded",
	"data-sources-changed",
]);

const activeTab = ref("elements");

const PALETTE_ITEMS = [
	{
		id: "text",
		type: "text",
		symbology: null,
		label: "Metin",
		desc: "Sabit veya dinamik metin alanı",
	},
	{
		id: "barcode_1d",
		type: "barcode_1d",
		symbology: "code128",
		label: "Barkod 1D",
		desc: "Code 128 / EAN-13 / Code 39",
	},
	{
		id: "qr",
		type: "barcode_2d",
		symbology: "qr",
		label: "QR Kod",
		desc: "2D QR barkod alanı",
	},
	{
		id: "datamatrix",
		type: "barcode_2d",
		symbology: "datamatrix",
		label: "DataMatrix",
		desc: "2D DataMatrix barkod alanı",
	},
	{
		id: "line",
		type: "line",
		symbology: null,
		label: "Çizgi",
		desc: "Yatay veya dikey ayırıcı",
	},
	{
		id: "box",
		type: "box",
		symbology: null,
		label: "Kutu",
		desc: "Çerçeve veya dolgulu dikdörtgen",
	},
	{
		id: "image",
		type: "image",
		symbology: null,
		label: "Görsel",
		desc: "Logo veya monochrome resim (GFA)",
	},
];

function handleDragStart(event, item) {
	if (!event.dataTransfer) return;
	event.dataTransfer.effectAllowed = "copy";
	event.dataTransfer.setData(
		"application/x-zebra-element",
		JSON.stringify({
			type: item.type,
			symbology: item.symbology,
		})
	);
}

function handleClick(item) {
	emit("add-element", {
		type: item.type,
		symbology: item.symbology,
	});
}
</script>

<template>
	<aside class="zd-sidebar">
		<div class="zd-sidebar-tabs" role="tablist">
			<button
				type="button"
				role="tab"
				class="zd-tab-btn"
				:class="{ active: activeTab === 'elements' }"
				:aria-selected="activeTab === 'elements'"
				@click="activeTab = 'elements'"
			>
				Öğeler
			</button>
			<button
				type="button"
				role="tab"
				class="zd-tab-btn"
				:class="{ active: activeTab === 'data' }"
				:aria-selected="activeTab === 'data'"
				@click="activeTab = 'data'"
			>
				Veri
			</button>
		</div>

		<div class="zd-sidebar-body">
			<div v-show="activeTab === 'elements'" class="zd-palette">
				<p class="zd-palette-hint">
					Öğeyi sürükleyip tuvale bırakın veya tıklayarak ekleyin.
				</p>

				<button
					v-for="item in PALETTE_ITEMS"
					:key="item.id"
					type="button"
					class="zd-palette-item"
					draggable="true"
					@dragstart="handleDragStart($event, item)"
					@click="handleClick(item)"
				>
					<span class="zd-palette-icon" aria-hidden="true">
						<svg v-if="item.id === 'text'" viewBox="0 0 20 20" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.6">
							<path d="M4 5h12M10 5v11M7 16h6" stroke-linecap="round" />
						</svg>
						<svg v-else-if="item.id === 'barcode_1d'" viewBox="0 0 20 20" width="18" height="18" fill="currentColor">
							<rect x="2" y="4" width="1.8" height="12" />
							<rect x="5" y="4" width="1" height="12" />
							<rect x="7.5" y="4" width="2.2" height="12" />
							<rect x="11" y="4" width="1.2" height="12" />
							<rect x="13.5" y="4" width="2" height="12" />
							<rect x="16.8" y="4" width="1.2" height="12" />
						</svg>
						<svg v-else-if="item.id === 'qr'" viewBox="0 0 20 20" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.5">
							<rect x="3" y="3" width="5.5" height="5.5" />
							<rect x="11.5" y="3" width="5.5" height="5.5" />
							<rect x="3" y="11.5" width="5.5" height="5.5" />
							<rect x="12" y="12" width="2" height="2" fill="currentColor" stroke="none" />
							<rect x="15" y="15" width="2" height="2" fill="currentColor" stroke="none" />
							<rect x="15" y="12" width="2" height="1.5" fill="currentColor" stroke="none" />
							<rect x="12" y="15" width="1.5" height="2" fill="currentColor" stroke="none" />
						</svg>
						<svg v-else-if="item.id === 'datamatrix'" viewBox="0 0 20 20" width="18" height="18" fill="currentColor">
							<rect x="3" y="3" width="2" height="14" />
							<rect x="3" y="15" width="14" height="2" />
							<rect x="7" y="3" width="2" height="2" />
							<rect x="11" y="3" width="2" height="2" />
							<rect x="15" y="3" width="2" height="2" />
							<rect x="15" y="7" width="2" height="2" />
							<rect x="15" y="11" width="2" height="2" />
							<rect x="7" y="7" width="3" height="3" />
							<rect x="11" y="10" width="2" height="3" />
							<rect x="7" y="11.5" width="2.5" height="2" />
						</svg>
						<svg v-else-if="item.id === 'line'" viewBox="0 0 20 20" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2">
							<line x1="3" y1="10" x2="17" y2="10" stroke-linecap="round" />
						</svg>
						<svg v-else-if="item.id === 'box'" viewBox="0 0 20 20" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.6">
							<rect x="3" y="5" width="14" height="10" rx="1" />
						</svg>
						<svg v-else viewBox="0 0 20 20" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.5">
							<rect x="3" y="4" width="14" height="12" rx="1.5" />
							<circle cx="7.5" cy="8.5" r="1.4" />
							<path d="M3.5 14l4-3.5 3 2.5 2.5-2 3.5 3" stroke-linecap="round" stroke-linejoin="round" />
						</svg>
					</span>
					<span class="zd-palette-meta">
						<span class="zd-palette-label">{{ item.label }}</span>
						<span class="zd-palette-desc">{{ item.desc }}</span>
					</span>
				</button>
			</div>

			<div v-show="activeTab === 'data'" class="zd-data-wrap">
				<DataSourcePanel
					:state="state"
					@quick-add-binding="emit('quick-add-binding', $event)"
					@schema-loaded="emit('schema-loaded', $event)"
					@data-sources-changed="emit('data-sources-changed', $event)"
				/>
			</div>
		</div>
	</aside>
</template>

<style scoped>
.zd-sidebar {
	width: 288px;
	flex-shrink: 0;
	display: flex;
	flex-direction: column;
	background: var(--card-bg, #ffffff);
	border-right: 1px solid var(--border-color, #d1d8dd);
	min-height: 0;
	overflow: hidden;
}

.zd-sidebar-tabs {
	display: grid;
	grid-template-columns: 1fr 1fr;
	border-bottom: 1px solid var(--border-color, #d1d8dd);
	flex-shrink: 0;
}

.zd-tab-btn {
	height: 36px;
	border: none;
	border-bottom: 2px solid transparent;
	background: transparent;
	color: var(--text-muted, #687178);
	font-size: 12.5px;
	font-weight: 600;
	cursor: pointer;
	transition: color 0.12s ease, border-color 0.12s ease;
}

.zd-tab-btn:hover {
	color: var(--text-color, #1f272e);
}

.zd-tab-btn.active {
	color: var(--primary, #2490ef);
	border-bottom-color: var(--primary, #2490ef);
	background: var(--bg-color, #f4f5f6);
}

.zd-sidebar-body {
	flex: 1;
	min-height: 0;
	overflow-y: auto;
}

.zd-palette {
	padding: 10px;
	display: flex;
	flex-direction: column;
	gap: 7px;
}

.zd-palette-hint {
	margin: 0 0 4px;
	font-size: 11.5px;
	color: var(--text-muted, #687178);
	line-height: 1.4;
}

.zd-palette-item {
	display: flex;
	align-items: center;
	gap: 10px;
	width: 100%;
	padding: 9px 10px;
	border: 1px solid var(--border-color, #d1d8dd);
	border-radius: 6px;
	background: var(--bg-color, #f8f9fa);
	color: var(--text-color, #1f272e);
	cursor: grab;
	text-align: left;
	transition: border-color 0.12s ease, background-color 0.12s ease, transform 0.08s ease;
}

.zd-palette-item:hover {
	border-color: var(--primary, #2490ef);
	background: var(--control-bg, #eef2f6);
}

.zd-palette-item:active {
	cursor: grabbing;
	transform: scale(0.99);
}

.zd-palette-icon {
	width: 30px;
	height: 30px;
	border-radius: 6px;
	display: inline-flex;
	align-items: center;
	justify-content: center;
	background: var(--card-bg, #ffffff);
	border: 1px solid var(--border-color, #d1d8dd);
	color: var(--primary, #2490ef);
	flex-shrink: 0;
}

.zd-palette-meta {
	display: flex;
	flex-direction: column;
	min-width: 0;
}

.zd-palette-label {
	font-size: 12.5px;
	font-weight: 600;
	line-height: 1.25;
}

.zd-palette-desc {
	font-size: 11px;
	color: var(--text-muted, #687178);
	line-height: 1.3;
}

.zd-data-wrap {
	height: 100%;
}
</style>
