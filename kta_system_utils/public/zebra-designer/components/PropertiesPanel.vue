<script setup>
import { computed, reactive, ref } from "vue";

const props = defineProps({
	state: {
		type: Object,
		required: true,
	},
	schemas: {
		type: Object,
		default: () => ({}),
	},
	statusMessage: {
		type: String,
		default: "",
	},
});

const MAX_IMAGE_BYTES = 2 * 1024 * 1024;
const ALLOWED_IMAGE_TYPES = new Set(["image/png", "image/jpeg"]);
const ALLOWED_IMAGE_EXT_RE = /\.(png|jpe?g)$/i;

const TYPE_LABELS = {
	text: "Metin",
	barcode_1d: "Barkod 1D",
	barcode_2d: "Barkod 2D",
	line: "Çizgi",
	box: "Kutu",
	image: "Görsel",
};

const SYS_FIELDS = [
	{ fieldname: "print_date", label: "Yazdırma Tarihi (GG.AA.YYYY)" },
	{ fieldname: "print_date_iso", label: "Yazdırma Tarihi (ISO)" },
	{ fieldname: "print_time", label: "Yazdırma Saati" },
	{ fieldname: "current_user", label: "Kullanıcı ID" },
	{ fieldname: "current_user_fullname", label: "Kullanıcı Adı Soyadı" },
];

const activeTab = ref("properties");
const copied = ref(false);
const contentInputRef = ref(null);
const convertingImage = ref(false);
const imageErrors = reactive({});
const pendingImages = reactive({});

const selected = computed(() => props.state.selectedElement.value);
const meta = computed(() => props.state.meta.value || {});
const compiledZpl = computed(() => props.state.compiledZpl.value || "");
const elementCount = computed(() => props.state.layout.value?.elements?.length || 0);
const selectedIndex = computed(() => {
	const id = selected.value?.id;
	if (!id) return -1;
	return (props.state.layout.value?.elements || []).findIndex((el) => el.id === id);
});
const canMoveUp = computed(
	() => selectedIndex.value >= 0 && selectedIndex.value < elementCount.value - 1
);
const canMoveDown = computed(() => selectedIndex.value > 0);

const bindableOptions = computed(() => {
	const ds = props.state.dataSources.value || {};
	const primary = ds.primary_doctype || "";
	const options = [];

	if (primary) {
		const primarySchema = props.schemas?.[primary];
		for (const f of primarySchema?.fields || []) {
			options.push({
				token: `{data.doc.${f.fieldname}}`,
				label: `${f.label || f.fieldname} (doc.${f.fieldname})`,
			});
		}

		for (const j of ds.joins || []) {
			const jSchema = props.schemas?.[j.target_doctype];
			for (const f of jSchema?.fields || []) {
				options.push({
					token: `{data.${j.alias}.${f.fieldname}}`,
					label: `${f.label || f.fieldname} (${j.alias}.${f.fieldname})`,
				});
			}
		}

		if (ds.child_table?.enabled && ds.child_table?.fieldname) {
			const srcAlias = ds.child_table.source_alias || "doc";
			let srcDt = primary;
			if (srcAlias !== "doc") {
				const joinMatch = (ds.joins || []).find((j) => j.alias === srcAlias);
				srcDt = joinMatch?.target_doctype || primary;
			}
			const srcSchema = props.schemas?.[srcDt];
			const tblMeta = (srcSchema?.table_fields || []).find(
				(tf) => tf.fieldname === ds.child_table.fieldname
			);
			const childSchema = tblMeta?.options ? props.schemas?.[tblMeta.options] : null;
			const cAlias = ds.child_table.alias || "row";
			for (const f of childSchema?.fields || []) {
				options.push({
					token: `{data.${cAlias}.${f.fieldname}}`,
					label: `${f.label || f.fieldname} (${cAlias}.${f.fieldname})`,
				});
			}
		}

		for (const cf of ds.computed_fields || []) {
			if (cf?.alias) {
				options.push({
					token: `{data.calc.${cf.alias}}`,
					label: `Hesaplanmış: ${cf.alias} (calc.${cf.alias})`,
				});
			}
		}
	} else {
		for (const v of ds.manual_variables || []) {
			if (v?.name) {
				options.push({
					token: `{data.${v.name}}`,
					label: `${v.label || v.name} (${v.name})`,
				});
			}
		}
	}

	for (const sf of SYS_FIELDS) {
		options.push({
			token: `{data.sys.${sf.fieldname}}`,
			label: `${sf.label} (sys.${sf.fieldname})`,
		});
	}

	return options;
});

function patchSelected(patch, recordHistory = true) {
	const el = selected.value;
	if (!el) return;
	props.state.updateElement(el.id, patch, { recordHistory });
}

function commitHistory() {
	props.state.pushHistory();
}

function updateNumField(key, rawValue, { min = -Infinity, max = Infinity, integer = false, nullable = false, recordHistory = true } = {}) {
	if (rawValue === "" || rawValue === null || rawValue === undefined) {
		if (nullable) {
			patchSelected({ [key]: null }, recordHistory);
		}
		return;
	}
	const parsed = integer ? parseInt(rawValue, 10) : Number(rawValue);
	if (!Number.isFinite(parsed)) return;
	const clamped = Math.max(min, Math.min(max, parsed));
	const finalVal = integer ? clamped : Math.round(clamped * 100) / 100;
	patchSelected({ [key]: finalVal }, recordHistory);
}

function updateMetaField(key, rawValue, { min = -Infinity, max = Infinity, integer = false, nullable = false } = {}) {
	if (rawValue === "" || rawValue === null || rawValue === undefined) {
		if (!nullable) return;
		props.state.meta.value = { ...meta.value, [key]: null };
		props.state.dirty.value = true;
		props.state.pushHistory();
		return;
	}
	const parsed = integer ? parseInt(rawValue, 10) : Number(rawValue);
	if (!Number.isFinite(parsed)) return;
	const clamped = Math.max(min, Math.min(max, parsed));
	const finalVal = integer ? clamped : Math.round(clamped * 100) / 100;
	props.state.meta.value = { ...meta.value, [key]: finalVal };
	props.state.dirty.value = true;
	props.state.pushHistory();
}

function updateDpi(rawValue) {
	const dpi = Number(rawValue) === 300 ? 300 : 203;
	props.state.meta.value = { ...meta.value, dpi };
	props.state.dirty.value = true;
	props.state.pushHistory();
}

function insertBinding(event) {
	const selectEl = event.target;
	const token = selectEl.value;
	if (!token || !selected.value) return;

	const current = String(selected.value.content ?? "");
	const inputNode = contentInputRef.value;
	let nextContent = `${current}${token}`;
	if (inputNode && typeof inputNode.selectionStart === "number") {
		const start = inputNode.selectionStart;
		const end = inputNode.selectionEnd ?? start;
		nextContent = `${current.slice(0, start)}${token}${current.slice(end)}`;
	}
	patchSelected({ content: nextContent }, true);
	selectEl.value = "";
}

function isSafePngDataUri(value) {
	return typeof value === "string" && value.startsWith("data:image/png;base64,");
}

function handleImageFilePick(event) {
	const el = selected.value;
	const inputEl = event.target;
	const file = inputEl?.files?.[0];
	if (!el || !file) return;

	delete imageErrors[el.id];

	const validType = ALLOWED_IMAGE_TYPES.has(file.type) || ALLOWED_IMAGE_EXT_RE.test(file.name || "");
	if (!validType) {
		imageErrors[el.id] = "Sadece PNG veya JPG/JPEG dosyaları desteklenir.";
		inputEl.value = "";
		return;
	}

	if (file.size > MAX_IMAGE_BYTES) {
		imageErrors[el.id] = "Görsel boyutu en fazla 2 MB olabilir.";
		inputEl.value = "";
		return;
	}

	const reader = new FileReader();
	reader.onload = () => {
		if (typeof reader.result === "string") {
			pendingImages[el.id] = {
				dataUri: reader.result,
				fileName: file.name,
			};
		}
	};
	reader.onerror = () => {
		imageErrors[el.id] = "Dosya okunamadı.";
	};
	reader.readAsDataURL(file);
	inputEl.value = "";
}

async function handleConvertImage() {
	const el = selected.value;
	if (!el || el.type !== "image") return;

	const targetId = el.id;
	const fallbackPreview = el.preview_png_base64 || "";
	const sourceDataUri = pendingImages[targetId]?.dataUri || fallbackPreview;
	if (!sourceDataUri) {
		imageErrors[targetId] = "Önce bir PNG veya JPG görseli seçin.";
		return;
	}

	delete imageErrors[targetId];
	convertingImage.value = true;
	try {
		const res = await props.state.convertImageToGfa({
			image_base64: sourceDataUri,
			width_mm: Number(el.w || 20),
			height_mm: Number(el.h || 20),
			dpi: Number(meta.value.dpi || 203),
			threshold: Number(el.threshold ?? 128),
			dither: Boolean(el.dither),
		});
		if (!res || !res.gfa_data) {
			throw new Error("Sunucudan geçerli GFA çıktısı alınamadı.");
		}
		const stillExists = (props.state.layout.value?.elements || []).some(
			(item) => item.id === targetId
		);
		if (!stillExists) {
			return;
		}
		props.state.updateElement(
			targetId,
			{
				gfa_data: res.gfa_data,
				total_bytes: Number(res.total_bytes || 0),
				bytes_per_row: Number(res.bytes_per_row || 0),
				preview_png_base64: res.preview_png_base64 || fallbackPreview,
			},
			{ recordHistory: true }
		);
	} catch (err) {
		imageErrors[targetId] = err?.message || "Görsel GFA formatına dönüştürülemedi.";
	} finally {
		convertingImage.value = false;
	}
}

async function copyZpl() {
	const text = compiledZpl.value;
	if (!text) return;
	try {
		if (navigator.clipboard && typeof navigator.clipboard.writeText === "function") {
			await navigator.clipboard.writeText(text);
		} else {
			const textarea = document.createElement("textarea");
			textarea.value = text;
			textarea.style.position = "fixed";
			textarea.style.opacity = "0";
			document.body.appendChild(textarea);
			textarea.select();
			document.execCommand("copy");
			document.body.removeChild(textarea);
		}
		copied.value = true;
		setTimeout(() => {
			copied.value = false;
		}, 1800);
	} catch {
		copied.value = false;
	}
}
</script>

<template>
	<aside class="zd-inspector">
		<div class="zd-inspector-tabs" role="tablist">
			<button
				type="button"
				role="tab"
				class="zd-tab-btn"
				:class="{ active: activeTab === 'properties' }"
				:aria-selected="activeTab === 'properties'"
				@click="activeTab = 'properties'"
			>
				Özellikler
			</button>
			<button
				type="button"
				role="tab"
				class="zd-tab-btn"
				:class="{ active: activeTab === 'zpl' }"
				:aria-selected="activeTab === 'zpl'"
				@click="activeTab = 'zpl'"
			>
				Ham ZPL
			</button>
		</div>

		<!-- Tab 1: Properties -->
		<div v-show="activeTab === 'properties'" class="zd-inspector-body">
			<template v-if="selected">
				<div class="zd-sel-header">
					<span class="zd-sel-title">{{ TYPE_LABELS[selected.type] || selected.type }}</span>
					<span class="zd-sel-index">Katman {{ selectedIndex + 1 }} / {{ elementCount }}</span>
				</div>

				<!-- Layer & quick actions -->
				<div class="zd-action-grid">
					<button
						type="button"
						class="zd-btn zd-btn-sm"
						:disabled="!canMoveUp"
						title="Bir katman öne al"
						@click="state.moveLayer('up')"
					>
						Öne Al
					</button>
					<button
						type="button"
						class="zd-btn zd-btn-sm"
						:disabled="!canMoveDown"
						title="Bir katman arkaya al"
						@click="state.moveLayer('down')"
					>
						Arkaya Al
					</button>
					<button
						type="button"
						class="zd-btn zd-btn-sm"
						title="Öğeyi çoğalt"
						@click="state.duplicateSelected()"
					>
						Çoğalt
					</button>
					<button
						type="button"
						class="zd-btn zd-btn-sm zd-btn-danger"
						title="Öğeyi sil (Delete)"
						@click="state.deleteSelected()"
					>
						Sil
					</button>
				</div>

				<!-- Geometry -->
				<section class="zd-section">
					<h4 class="zd-section-title">Konum ve Boyut (mm)</h4>
					<div class="zd-grid-2">
						<label class="zd-field">
							<span>X (mm)</span>
							<input
								type="number"
								class="zd-input"
								step="0.5"
								:value="selected.x"
								@input="updateNumField('x', $event.target.value, { recordHistory: false })"
								@change="commitHistory"
							/>
						</label>
						<label class="zd-field">
							<span>Y (mm)</span>
							<input
								type="number"
								class="zd-input"
								step="0.5"
								:value="selected.y"
								@input="updateNumField('y', $event.target.value, { recordHistory: false })"
								@change="commitHistory"
							/>
						</label>
						<label class="zd-field">
							<span>Genişlik (mm)</span>
							<input
								type="number"
								class="zd-input"
								step="0.5"
								:min="selected.type === 'line' ? 0.5 : 1"
								:value="selected.w"
								@input="updateNumField('w', $event.target.value, { min: selected.type === 'line' ? 0.5 : 1, recordHistory: false })"
								@change="commitHistory"
							/>
						</label>
						<label class="zd-field">
							<span>Yükseklik (mm)</span>
							<input
								type="number"
								class="zd-input"
								step="0.5"
								:min="selected.type === 'line' ? 0.5 : 1"
								:value="selected.h"
								@input="updateNumField('h', $event.target.value, { min: selected.type === 'line' ? 0.5 : 1, recordHistory: false })"
								@change="commitHistory"
							/>
						</label>
					</div>

					<label class="zd-field">
						<span>Döndürme</span>
						<select
							class="zd-select"
							:value="selected.rotation || 'N'"
							@change="patchSelected({ rotation: $event.target.value }, true)"
						>
							<option value="N">0° (Normal)</option>
							<option value="R">90° (Sağa)</option>
							<option value="I">180° (Ters)</option>
							<option value="B">270° (Sola)</option>
						</select>
					</label>
				</section>

				<!-- Text Controls -->
				<section v-if="selected.type === 'text'" class="zd-section">
					<h4 class="zd-section-title">Metin Özellikleri</h4>
					<label class="zd-field">
						<span>İçerik</span>
						<textarea
							ref="contentInputRef"
							class="zd-textarea"
							rows="3"
							:value="selected.content"
							@input="patchSelected({ content: $event.target.value }, false)"
							@change="commitHistory"
						/>
					</label>

					<label class="zd-field">
						<span>Veri Alanı Ekle</span>
						<select class="zd-select" value="" @change="insertBinding">
							<option value="">Alan seçip ekle...</option>
							<option v-for="opt in bindableOptions" :key="opt.token" :value="opt.token">
								{{ opt.label }}
							</option>
						</select>
					</label>

					<label class="zd-field">
						<span>Yazı Tipi</span>
						<select
							class="zd-select"
							:value="selected.font || '0'"
							title="Türkçe karakterler (ğ, ş, ı, İ, ö, ü, ç) için Font 0 önerilir. D/E bitmap fontlarının Türkçe desteği yazıcı firmware sürümüne bağlıdır."
							@change="patchSelected({ font: $event.target.value }, true)"
						>
							<option value="0">0 — Varsayılan (Türkçe Uyumlu)</option>
							<option value="D">D — Bit Eşlem (Firmware bağlı TR)</option>
							<option value="E">E — Bit Eşlem (Firmware bağlı TR)</option>
						</select>
					</label>
					<p
						v-if="selected.font === 'D' || selected.font === 'E'"
						class="zd-warn-note"
					>
						Uyarı: D/E fontlarında Türkçe karakter desteği (ğ, ş, ı, İ, ö, ü, ç) yazıcı firmware'ine bağlıdır.
					</p>

					<div class="zd-grid-2">
						<label class="zd-field">
							<span>Font Yüks. (mm)</span>
							<input
								type="number"
								class="zd-input"
								min="1"
								step="0.5"
								:value="selected.font_height_mm"
								@input="updateNumField('font_height_mm', $event.target.value, { min: 1, recordHistory: false })"
								@change="commitHistory"
							/>
						</label>
						<label class="zd-field">
							<span>Font Geniş. (mm)</span>
							<input
								type="number"
								class="zd-input"
								min="0.5"
								step="0.5"
								placeholder="Oto"
								:value="selected.font_width_mm ?? ''"
								@input="updateNumField('font_width_mm', $event.target.value, { min: 0.5, nullable: true, recordHistory: false })"
								@change="commitHistory"
							/>
						</label>
						<label class="zd-field">
							<span>Yatay Hizalama</span>
							<select
								class="zd-select"
								:value="selected.align || 'L'"
								@change="patchSelected({ align: $event.target.value }, true)"
							>
								<option value="L">Sol</option>
								<option value="C">Orta</option>
								<option value="R">Sağ</option>
							</select>
						</label>
						<label class="zd-field">
							<span>Dikey Hizalama</span>
							<select
								class="zd-select"
								:value="selected.valign || 'T'"
								@change="patchSelected({ valign: $event.target.value }, true)"
							>
								<option value="T">Üst</option>
								<option value="M">Orta</option>
								<option value="B">Alt</option>
							</select>
						</label>
						<label class="zd-field">
							<span>Maks. Satır</span>
							<input
								type="number"
								class="zd-input"
								min="1"
								step="1"
								:value="selected.max_lines ?? 1"
								@input="updateNumField('max_lines', $event.target.value, { min: 1, integer: true, recordHistory: false })"
								@change="commitHistory"
							/>
						</label>
					</div>

					<label class="zd-check-row">
						<input
							type="checkbox"
							:checked="Boolean(selected.reverse)"
							@change="patchSelected({ reverse: $event.target.checked }, true)"
						/>
						<span>Ters Baskı (^FR)</span>
					</label>
				</section>

				<!-- 1D Barcode Controls -->
				<section v-else-if="selected.type === 'barcode_1d'" class="zd-section">
					<h4 class="zd-section-title">1D Barkod Özellikleri</h4>
					<label class="zd-field">
						<span>Semboloji</span>
						<select
							class="zd-select"
							:value="selected.symbology || 'code128'"
							@change="patchSelected({ symbology: $event.target.value }, true)"
						>
							<option value="code128">Code 128</option>
							<option value="ean13">EAN-13</option>
							<option value="code39">Code 39</option>
						</select>
					</label>

					<label class="zd-field">
						<span>İçerik</span>
						<input
							ref="contentInputRef"
							type="text"
							class="zd-input"
							:value="selected.content"
							@input="patchSelected({ content: $event.target.value }, false)"
							@change="commitHistory"
						/>
					</label>

					<label class="zd-field">
						<span>Veri Alanı Ekle</span>
						<select class="zd-select" value="" @change="insertBinding">
							<option value="">Alan seçip ekle...</option>
							<option v-for="opt in bindableOptions" :key="opt.token" :value="opt.token">
								{{ opt.label }}
							</option>
						</select>
					</label>

					<label class="zd-field">
						<span>Modül Genişliği (1–5)</span>
						<input
							type="number"
							class="zd-input"
							min="1"
							max="5"
							step="1"
							:value="selected.module_width ?? 2"
							@input="updateNumField('module_width', $event.target.value, { min: 1, max: 5, integer: true, recordHistory: false })"
							@change="commitHistory"
						/>
					</label>

					<label class="zd-check-row">
						<input
							type="checkbox"
							:checked="selected.show_text !== false"
							@change="patchSelected({ show_text: $event.target.checked }, true)"
						/>
						<span>Barkod altında metin göster</span>
					</label>
				</section>

				<!-- 2D Barcode Controls -->
				<section v-else-if="selected.type === 'barcode_2d'" class="zd-section">
					<h4 class="zd-section-title">2D Barkod Özellikleri</h4>
					<label class="zd-field">
						<span>Semboloji</span>
						<select
							class="zd-select"
							:value="selected.symbology || 'qr'"
							@change="patchSelected({ symbology: $event.target.value }, true)"
						>
							<option value="qr">QR Kod</option>
							<option value="datamatrix">DataMatrix</option>
						</select>
					</label>

					<label class="zd-field">
						<span>İçerik</span>
						<textarea
							ref="contentInputRef"
							class="zd-textarea"
							rows="2"
							:value="selected.content"
							@input="patchSelected({ content: $event.target.value }, false)"
							@change="commitHistory"
						/>
					</label>

					<label class="zd-field">
						<span>Veri Alanı Ekle</span>
						<select class="zd-select" value="" @change="insertBinding">
							<option value="">Alan seçip ekle...</option>
							<option v-for="opt in bindableOptions" :key="opt.token" :value="opt.token">
								{{ opt.label }}
							</option>
						</select>
					</label>

					<div class="zd-grid-2">
						<label class="zd-field">
							<span>Büyütme (2–10)</span>
							<input
								type="number"
								class="zd-input"
								min="2"
								max="10"
								step="1"
								:value="selected.magnification ?? 4"
								@input="updateNumField('magnification', $event.target.value, { min: 2, max: 10, integer: true, recordHistory: false })"
								@change="commitHistory"
							/>
						</label>
						<label v-if="selected.symbology !== 'datamatrix'" class="zd-field">
							<span>Hata Düzeltme</span>
							<select
								class="zd-select"
								:value="selected.error_correction || 'M'"
								@change="patchSelected({ error_correction: $event.target.value }, true)"
							>
								<option value="L">L (%7)</option>
								<option value="M">M (%15)</option>
								<option value="Q">Q (%25)</option>
								<option value="H">H (%30)</option>
							</select>
						</label>
					</div>
				</section>

				<!-- Line / Box Controls -->
				<section v-else-if="selected.type === 'line' || selected.type === 'box'" class="zd-section">
					<h4 class="zd-section-title">
						{{ selected.type === "line" ? "Çizgi Özellikleri" : "Kutu Özellikleri" }}
					</h4>
					<div class="zd-grid-2">
						<label class="zd-field">
							<span>Kalınlık (mm)</span>
							<input
								type="number"
								class="zd-input"
								min="0.1"
								step="0.1"
								:disabled="Boolean(selected.filled)"
								:value="selected.thickness_mm ?? 0.4"
								@input="updateNumField('thickness_mm', $event.target.value, { min: 0.1, recordHistory: false })"
								@change="commitHistory"
							/>
						</label>
						<label class="zd-field">
							<span>Renk</span>
							<select
								class="zd-select"
								:value="selected.color || 'B'"
								@change="patchSelected({ color: $event.target.value }, true)"
							>
								<option value="B">Siyah (B)</option>
								<option value="W">Beyaz (W)</option>
							</select>
						</label>
					</div>

					<label class="zd-field">
						<span>Köşe Yuvarlaklığı (0–8): {{ selected.rounding ?? 0 }}</span>
						<input
							type="range"
							class="zd-range"
							min="0"
							max="8"
							step="1"
							:value="selected.rounding ?? 0"
							@input="updateNumField('rounding', $event.target.value, { min: 0, max: 8, integer: true, recordHistory: false })"
							@change="commitHistory"
						/>
					</label>

					<label class="zd-check-row">
						<input
							type="checkbox"
							:checked="Boolean(selected.filled)"
							@change="patchSelected({ filled: $event.target.checked }, true)"
						/>
						<span>İçi Dolu</span>
					</label>
					<label class="zd-check-row">
						<input
							type="checkbox"
							:checked="Boolean(selected.reverse)"
							@change="patchSelected({ reverse: $event.target.checked }, true)"
						/>
						<span>Ters Baskı (^FR)</span>
					</label>
				</section>

				<!-- Image Controls -->
				<section v-else-if="selected.type === 'image'" class="zd-section">
					<h4 class="zd-section-title">Görsel Özellikleri (GFA)</h4>

					<div class="zd-field">
						<span>PNG / JPG Dosyası (≤ 2 MB)</span>
						<input
							type="file"
							accept="image/png,image/jpeg"
							class="zd-file-input"
							@change="handleImageFilePick"
						/>
						<span v-if="pendingImages[selected.id]" class="zd-hint-text">
							Seçili dosya: {{ pendingImages[selected.id].fileName }}
						</span>
					</div>

					<label class="zd-field">
						<span>Eşik Değeri (Threshold): {{ selected.threshold ?? 128 }}</span>
						<input
							type="range"
							class="zd-range"
							min="0"
							max="255"
							step="1"
							:value="selected.threshold ?? 128"
							@input="updateNumField('threshold', $event.target.value, { min: 0, max: 255, integer: true, recordHistory: false })"
							@change="commitHistory"
						/>
					</label>

					<label class="zd-check-row">
						<input
							type="checkbox"
							:checked="Boolean(selected.dither)"
							@change="patchSelected({ dither: $event.target.checked }, true)"
						/>
						<span>Dither (Floyd-Steinberg)</span>
					</label>

					<button
						type="button"
						class="zd-btn zd-btn-primary zd-btn-full"
						:disabled="convertingImage"
						@click="handleConvertImage"
					>
						{{ convertingImage ? "Dönüştürülüyor..." : "Dönüştür / Güncelle" }}
					</button>

					<p v-if="imageErrors[selected.id]" class="zd-error-note">
						{{ imageErrors[selected.id] }}
					</p>

					<div v-if="isSafePngDataUri(selected.preview_png_base64)" class="zd-img-preview-box">
						<img
							:src="selected.preview_png_base64"
							alt="Dönüştürülen önizleme"
							class="zd-img-thumb"
						/>
						<span class="zd-hint-text">
							{{ selected.total_bytes || 0 }} bayt · {{ selected.bytes_per_row || 0 }} bayt/satır
						</span>
					</div>
				</section>
			</template>

			<!-- No selection: Label Settings -->
			<template v-else>
				<div class="zd-sel-header">
					<span class="zd-sel-title">Etiket Ayarları</span>
					<span class="zd-sel-index">{{ elementCount }} öğe</span>
				</div>

				<section class="zd-section">
					<div class="zd-grid-2">
						<label class="zd-field">
							<span>Genişlik (mm)</span>
							<input
								type="number"
								class="zd-input"
								min="5"
								max="300"
								step="0.5"
								:value="meta.label_width_mm"
								@change="updateMetaField('label_width_mm', $event.target.value, { min: 5, max: 300 })"
							/>
						</label>
						<label class="zd-field">
							<span>Yükseklik (mm)</span>
							<input
								type="number"
								class="zd-input"
								min="5"
								max="400"
								step="0.5"
								:value="meta.label_height_mm"
								@change="updateMetaField('label_height_mm', $event.target.value, { min: 5, max: 400 })"
							/>
						</label>
					</div>

					<label class="zd-field">
						<span>Çözünürlük (DPI)</span>
						<select
							class="zd-select"
							:value="meta.dpi || 203"
							@change="updateDpi($event.target.value)"
						>
							<option :value="203">203 DPI (8 dot/mm)</option>
							<option :value="300">300 DPI (12 dot/mm)</option>
						</select>
					</label>

					<div class="zd-grid-2">
						<label class="zd-field">
							<span>Koyuluk (^MD)</span>
							<input
								type="number"
								class="zd-input"
								min="0"
								max="30"
								step="1"
								placeholder="Varsayılan"
								:value="meta.print_darkness ?? ''"
								@change="updateMetaField('print_darkness', $event.target.value, { min: 0, max: 30, integer: true, nullable: true })"
							/>
						</label>
						<label class="zd-field">
							<span>Baskı Hızı (^PR)</span>
							<input
								type="number"
								class="zd-input"
								min="2"
								max="12"
								step="1"
								placeholder="Varsayılan"
								:value="meta.print_speed ?? ''"
								@change="updateMetaField('print_speed', $event.target.value, { min: 2, max: 12, integer: true, nullable: true })"
							/>
						</label>
					</div>
				</section>

				<p class="zd-hint-text">
					Bir öğenin özelliklerini düzenlemek için tasarım tuvalinde üzerine tıklayın.
				</p>
			</template>

			<p v-if="statusMessage" class="zd-status-note">{{ statusMessage }}</p>
		</div>

		<!-- Tab 2: Raw ZPL -->
		<div v-show="activeTab === 'zpl'" class="zd-inspector-body zd-zpl-tab">
			<div class="zd-zpl-header">
				<span class="zd-section-title">Canlı ZPL Çıktısı</span>
				<button type="button" class="zd-btn zd-btn-sm" :disabled="!compiledZpl" @click="copyZpl">
					{{ copied ? "Kopyalandı" : "Kopyala" }}
				</button>
			</div>
			<pre class="zd-zpl-code">{{ compiledZpl || "^XA\n^XZ" }}</pre>
		</div>
	</aside>
</template>

<style scoped>
.zd-inspector {
	width: 300px;
	flex-shrink: 0;
	display: flex;
	flex-direction: column;
	background: var(--card-bg, #ffffff);
	border-left: 1px solid var(--border-color, #d1d8dd);
	min-height: 0;
	overflow: hidden;
}

.zd-inspector-tabs {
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

.zd-inspector-body {
	flex: 1;
	min-height: 0;
	padding: 12px;
	overflow-y: auto;
	display: flex;
	flex-direction: column;
	gap: 12px;
}

.zd-sel-header {
	display: flex;
	align-items: center;
	justify-content: space-between;
	padding-bottom: 6px;
	border-bottom: 1px solid var(--border-color, #e5e7eb);
}

.zd-sel-title {
	font-size: 13px;
	font-weight: 700;
	color: var(--text-color, #1f272e);
}

.zd-sel-index {
	font-size: 11px;
	color: var(--text-muted, #687178);
}

.zd-action-grid {
	display: grid;
	grid-template-columns: repeat(4, 1fr);
	gap: 5px;
}

.zd-section {
	display: flex;
	flex-direction: column;
	gap: 8px;
	padding-bottom: 10px;
	border-bottom: 1px solid var(--border-color, #edf0f2);
}

.zd-section-title {
	margin: 0;
	font-size: 11px;
	font-weight: 700;
	text-transform: uppercase;
	letter-spacing: 0.04em;
	color: var(--text-muted, #687178);
}

.zd-grid-2 {
	display: grid;
	grid-template-columns: 1fr 1fr;
	gap: 8px;
}

.zd-field {
	display: flex;
	flex-direction: column;
	gap: 3px;
	font-size: 11.5px;
	color: var(--text-muted, #687178);
	margin: 0;
}

.zd-input,
.zd-select,
.zd-textarea {
	width: 100%;
	box-sizing: border-box;
	padding: 5px 7px;
	font-size: 12px;
	border-radius: 6px;
	border: 1px solid var(--border-color, #d1d8dd);
	background: var(--control-bg, #f8f9fa);
	color: var(--text-color, #1f272e);
	outline: none;
}

.zd-input,
.zd-select {
	height: 29px;
}

.zd-textarea {
	resize: vertical;
	min-height: 48px;
	font-family: inherit;
	line-height: 1.35;
}

.zd-input:focus,
.zd-select:focus,
.zd-textarea:focus {
	border-color: var(--primary, #2490ef);
	background: var(--card-bg, #ffffff);
}

.zd-input:disabled {
	opacity: 0.55;
	cursor: not-allowed;
}

.zd-range {
	width: 100%;
	accent-color: var(--primary, #2490ef);
}

.zd-file-input {
	font-size: 11px;
	color: var(--text-color, #1f272e);
}

.zd-check-row {
	display: flex;
	align-items: center;
	gap: 7px;
	font-size: 12px;
	color: var(--text-color, #1f272e);
	cursor: pointer;
	margin: 0;
}

.zd-btn {
	display: inline-flex;
	align-items: center;
	justify-content: center;
	height: 28px;
	padding: 0 8px;
	font-size: 11.5px;
	font-weight: 500;
	border-radius: 6px;
	border: 1px solid var(--border-color, #d1d8dd);
	background: var(--card-bg, #ffffff);
	color: var(--text-color, #1f272e);
	cursor: pointer;
	white-space: nowrap;
}

.zd-btn:hover:not(:disabled) {
	background: var(--control-bg, #f3f4f6);
}

.zd-btn:disabled {
	opacity: 0.45;
	cursor: not-allowed;
}

.zd-btn-sm {
	height: 26px;
	padding: 0 6px;
	font-size: 11px;
}

.zd-btn-primary {
	background: var(--primary, #2490ef);
	border-color: var(--primary, #2490ef);
	color: #ffffff;
}

.zd-btn-primary:hover:not(:disabled) {
	background: var(--primary, #2490ef);
	filter: brightness(0.94);
}

.zd-btn-danger {
	color: #dc2626;
	border-color: #fecaca;
}

.zd-btn-danger:hover:not(:disabled) {
	background: #fef2f2;
}

.zd-btn-full {
	width: 100%;
}

.zd-hint-text {
	margin: 0;
	font-size: 11px;
	line-height: 1.4;
	color: var(--text-muted, #687178);
}

.zd-warn-note {
	margin: 0;
	padding: 6px 8px;
	border-radius: 6px;
	background: #fffbeb;
	border: 1px solid #fcd34d;
	color: #92400e;
	font-size: 11px;
	line-height: 1.35;
}

.zd-error-note {
	margin: 0;
	padding: 6px 8px;
	border-radius: 6px;
	background: #fef2f2;
	border: 1px solid #fca5a5;
	color: #b91c1c;
	font-size: 11px;
	line-height: 1.35;
}

.zd-img-preview-box {
	display: flex;
	flex-direction: column;
	align-items: center;
	gap: 6px;
	padding: 8px;
	border-radius: 6px;
	border: 1px dashed var(--border-color, #d1d8dd);
	background: var(--bg-color, #f8f9fa);
}

.zd-img-thumb {
	max-width: 100%;
	max-height: 110px;
	image-rendering: pixelated;
	background: #ffffff;
	border: 1px solid var(--border-color, #d1d8dd);
}

.zd-status-note {
	margin: auto 0 0;
	padding-top: 8px;
	border-top: 1px solid var(--border-color, #edf0f2);
	font-size: 11px;
	color: var(--text-muted, #687178);
}

.zd-zpl-tab {
	gap: 8px;
}

.zd-zpl-header {
	display: flex;
	align-items: center;
	justify-content: space-between;
	gap: 8px;
	flex-shrink: 0;
}

.zd-zpl-code {
	flex: 1;
	min-height: 0;
	margin: 0;
	padding: 10px;
	border-radius: 6px;
	border: 1px solid var(--border-color, #d1d8dd);
	background: var(--bg-color, #f4f5f6);
	color: var(--text-color, #1f272e);
	font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
	font-size: 11px;
	line-height: 1.45;
	overflow: auto;
	white-space: pre;
	word-break: normal;
}
</style>
