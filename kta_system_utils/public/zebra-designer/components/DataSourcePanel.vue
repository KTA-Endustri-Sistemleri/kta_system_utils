<script setup>
import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from "vue";

const props = defineProps({
	state: {
		type: Object,
		required: true,
	},
});

const emit = defineEmits(["quick-add-binding", "schema-loaded", "data-sources-changed"]);

const FIELDNAME_RE = /^[A-Za-z_][A-Za-z0-9_]*$/;
const LOOKUP_OPERATORS = ["=", "!=", "like", "in"];
const COMPUTED_TYPES = [
	{ value: "template", label: "Şablon Birleştirme (template)" },
	{ value: "format_qty", label: "Miktar Formatla (format_qty)" },
	{ value: "format_date", label: "Tarih Formatla (format_date)" },
	{ value: "uppercase", label: "Büyük Harf (uppercase)" },
	{ value: "lowercase", label: "Küçük Harf (lowercase)" },
	{ value: "truncate", label: "Kısalt (truncate)" },
];
const SYS_FIELDS = [
	{ fieldname: "print_date", label: "Yazdırma Tarihi (GG.AA.YYYY)", fieldtype: "Date" },
	{ fieldname: "print_date_iso", label: "Yazdırma Tarihi (ISO)", fieldtype: "Date" },
	{ fieldname: "print_time", label: "Yazdırma Saati", fieldtype: "Time" },
	{ fieldname: "current_user", label: "Kullanıcı ID", fieldtype: "Data" },
	{ fieldname: "current_user_fullname", label: "Kullanıcı Adı Soyadı", fieldtype: "Data" },
];

const schemasByDoctype = reactive({});
const schemaErrors = reactive({});
const schemaLoading = ref(false);

const fieldSearch = ref("");
const doctypeInput = ref("");
const doctypeOptions = ref([]);
const showDoctypeDropdown = ref(false);
const dtWrapRef = ref(null);
let dtSearchTimer = null;

// Collapsible sections
const expanded = reactive({
	doc: true,
	joins: true,
	child: true,
	computed: true,
	sys: false,
});
const expandedJoinAliases = reactive({});

// Join Modal state
const showJoinModal = ref(false);
const joinError = ref("");
const joinDtOptions = ref([]);
const showJoinDtDropdown = ref(false);
const joinDtWrapRef = ref(null);
let joinDtTimer = null;
const joinForm = ref(createEmptyJoinForm());

// Child table inline error state
const childTableError = ref("");

// Computed field modal state
const showComputedModal = ref(false);
const computedError = ref("");
const computedForm = ref(createEmptyComputedForm());

// Manual variable add form state
const manualDraft = ref({ name: "", label: "", sample: "" });
const manualError = ref("");

const dataSources = computed(() => props.state.dataSources.value || {});
const primaryDoctype = computed(() => dataSources.value.primary_doctype || "");
const joins = computed(() => Array.isArray(dataSources.value.joins) ? dataSources.value.joins : []);
const childTable = computed(() => dataSources.value.child_table || { enabled: false });
const computedFields = computed(() =>
	Array.isArray(dataSources.value.computed_fields) ? dataSources.value.computed_fields : []
);
const manualVariables = computed(() =>
	Array.isArray(dataSources.value.manual_variables) ? dataSources.value.manual_variables : []
);

const availableAliases = computed(() => {
	const items = [{ alias: "doc", doctype: primaryDoctype.value }];
	for (const j of joins.value) {
		items.push({ alias: j.alias, doctype: j.target_doctype });
	}
	return items;
});

const primarySchema = computed(() => schemasByDoctype[primaryDoctype.value] || null);

const childSourceAlias = computed(() => childTable.value.source_alias || "doc");
const childSourceDoctype = computed(() => {
	const found = availableAliases.value.find((item) => item.alias === childSourceAlias.value);
	return found ? found.doctype : primaryDoctype.value;
});
const childSourceTableFields = computed(() => {
	const schema = schemasByDoctype[childSourceDoctype.value];
	return Array.isArray(schema?.table_fields) ? schema.table_fields : [];
});
const selectedChildTableMeta = computed(() =>
	childSourceTableFields.value.find((tf) => tf.fieldname === childTable.value.fieldname) || null
);
const childTargetDoctype = computed(() => selectedChildTableMeta.value?.options || "");
const childTargetSchema = computed(() => schemasByDoctype[childTargetDoctype.value] || null);

const joinSourceLinkFields = computed(() => {
	const found = availableAliases.value.find((item) => item.alias === joinForm.value.source_alias);
	const schema = found ? schemasByDoctype[found.doctype] : null;
	return Array.isArray(schema?.link_fields) ? schema.link_fields : [];
});

const joinTargetFields = computed(() => {
	const schema = schemasByDoctype[joinForm.value.target_doctype];
	return Array.isArray(schema?.fields) ? schema.fields : [];
});

const allBindablePaths = computed(() => {
	const out = [];
	if (primaryDoctype.value) {
		for (const f of primarySchema.value?.fields || []) {
			out.push({ path: `doc.${f.fieldname}`, label: `${f.label} (doc.${f.fieldname})` });
		}
		for (const j of joins.value) {
			for (const f of schemasByDoctype[j.target_doctype]?.fields || []) {
				out.push({ path: `${j.alias}.${f.fieldname}`, label: `${f.label} (${j.alias}.${f.fieldname})` });
			}
		}
		if (childTable.value.enabled && childTargetSchema.value) {
			const cAlias = childTable.value.alias || "row";
			for (const f of childTargetSchema.value.fields || []) {
				out.push({ path: `${cAlias}.${f.fieldname}`, label: `${f.label} (${cAlias}.${f.fieldname})` });
			}
		}
	} else {
		for (const v of manualVariables.value) {
			out.push({ path: v.name, label: `${v.label || v.name} (${v.name})` });
		}
	}
	for (const sf of SYS_FIELDS) {
		out.push({ path: `sys.${sf.fieldname}`, label: `${sf.label} (sys.${sf.fieldname})` });
	}
	return out;
});

function createEmptyJoinForm() {
	return {
		alias: "",
		type: "link",
		source_alias: "doc",
		source_field: "",
		target_doctype: "",
		filters: [{ field: "", operator: "=", value_source: "field", value: "" }],
		order_by: "",
		limit: 1,
	};
}

function createEmptyComputedForm() {
	return {
		alias: "",
		type: "template",
		expression: "",
		source_field: "",
		length: 30,
	};
}

function isBarcodeSuggested(field) {
	const name = String(field?.fieldname || "").toLowerCase();
	return name.includes("barcode") || name.includes("serial") || name.includes("batch") || name.includes("code");
}

function matchesSearch(fieldname, label) {
	const q = fieldSearch.value.trim().toLowerCase();
	if (!q) return true;
	return (
		String(fieldname || "").toLowerCase().includes(q) ||
		String(label || "").toLowerCase().includes(q)
	);
}

function filterFields(fields) {
	if (!Array.isArray(fields)) return [];
	return fields.filter((f) => matchesSearch(f.fieldname, f.label));
}

async function searchLinks(doctype, txt) {
	if (typeof window.frappe?.call !== "function") return [];
	try {
		const res = await window.frappe.call({
			method: "frappe.desk.search.search_link",
			args: { doctype, txt: txt || "", page_length: 10 },
		});
		const rows = Array.isArray(res?.results)
			? res.results
			: Array.isArray(res?.message)
				? res.message
				: [];
		return rows
			.map((r) => ({ value: r.value || r.name || "", description: r.description || "" }))
			.filter((r) => r.value);
	} catch {
		return [];
	}
}

async function fetchSchema(doctype, force = false) {
	const dt = String(doctype || "").trim();
	if (!dt) return null;
	if (!force && schemasByDoctype[dt]) {
		return schemasByDoctype[dt];
	}
	if (typeof window.frappe?.call !== "function") return null;
	schemaLoading.value = true;
	delete schemaErrors[dt];
	try {
		const res = await window.frappe.call({
			method: "kta_system_utils.kta_zebra_utils.designer_api.get_doctype_schema",
			args: { doctype: dt },
		});
		if (res?.message) {
			schemasByDoctype[dt] = res.message;
			emit("schema-loaded", { doctype: dt, schema: res.message });
			return res.message;
		}
		return null;
	} catch (err) {
		schemaErrors[dt] = err?.message || "Şema yüklenemedi.";
		return null;
	} finally {
		schemaLoading.value = false;
	}
}

async function hydrateSchemas() {
	if (primaryDoctype.value) {
		await fetchSchema(primaryDoctype.value);
	}
	for (const j of joins.value) {
		if (j.target_doctype) {
			await fetchSchema(j.target_doctype);
		}
	}
	if (childTable.value.enabled && childSourceDoctype.value) {
		await fetchSchema(childSourceDoctype.value);
		if (childTargetDoctype.value) {
			await fetchSchema(childTargetDoctype.value);
		}
	}
}

function updateDataSources(patch) {
	props.state.dataSources.value = {
		...dataSources.value,
		...patch,
	};
	props.state.dirty.value = true;
	emit("data-sources-changed", props.state.dataSources.value);
}

watch(
	primaryDoctype,
	async (next) => {
		doctypeInput.value = next || "";
		if (next) {
			await hydrateSchemas();
		}
	},
	{ immediate: true }
);

watch(
	() => props.state.templateName.value,
	() => {
		hydrateSchemas();
	}
);

watch(childTargetDoctype, (dt) => {
	if (dt) {
		fetchSchema(dt);
	}
});

// Primary Doctype controls
function onDoctypeInput(event) {
	doctypeInput.value = event.target.value;
	clearTimeout(dtSearchTimer);
	dtSearchTimer = setTimeout(async () => {
		doctypeOptions.value = await searchLinks("DocType", doctypeInput.value);
		showDoctypeDropdown.value = doctypeOptions.value.length > 0;
	}, 220);
}

async function onDoctypeFocus() {
	doctypeOptions.value = await searchLinks("DocType", doctypeInput.value);
	showDoctypeDropdown.value = doctypeOptions.value.length > 0;
}

async function applyPrimaryDoctype(dt) {
	const next = String(dt || "").trim();
	showDoctypeDropdown.value = false;
	doctypeInput.value = next;

	if (next === primaryDoctype.value) return;

	if (next) {
		const loaded = await fetchSchema(next, true);
		if (!loaded) {
			window.frappe?.show_alert?.({ message: `'${next}' şeması okunamadı.`, indicator: "red" });
			return;
		}
	}

	props.state.previewDocname.value = "";
	props.state.previewContext.value = {};
	props.state.previewRowIndex.value = 0;
	props.state.previewRowCount.value = 1;
	childTableError.value = "";
	updateDataSources({
		primary_doctype: next,
		joins: [],
		child_table: { enabled: false },
	});
}

// Drag & Quick-add helpers
function onFieldDragStart(event, binding, label, suggestedType = "text") {
	if (!event.dataTransfer) return;
	event.dataTransfer.effectAllowed = "copy";
	event.dataTransfer.setData(
		"application/x-zebra-binding",
		JSON.stringify({ binding, label, suggestedType })
	);
}

function quickAdd(binding, label, suggestedType) {
	emit("quick-add-binding", { binding, label, suggestedType });
}

// Joins Modal
function openJoinModal() {
	joinForm.value = createEmptyJoinForm();
	joinError.value = "";
	joinDtOptions.value = [];
	showJoinDtDropdown.value = false;
	showJoinModal.value = true;
}

async function onJoinSourceAliasChange(nextAlias) {
	joinForm.value.source_alias = nextAlias;
	joinForm.value.source_field = "";
	if (joinForm.value.type === "link") {
		joinForm.value.target_doctype = "";
		joinDtOptions.value = [];
		showJoinDtDropdown.value = false;
	}
	const found = availableAliases.value.find((item) => item.alias === nextAlias);
	if (found?.doctype) {
		await fetchSchema(found.doctype);
	}
}

function onJoinSourceFieldChange(fieldname) {
	joinForm.value.source_field = fieldname;
	const found = joinSourceLinkFields.value.find((f) => f.fieldname === fieldname);
	if (found?.options) {
		joinForm.value.target_doctype = found.options;
		if (!joinForm.value.alias) {
			joinForm.value.alias = fieldname.replace(/_name$|_id$/i, "");
		}
		fetchSchema(found.options);
	}
}

function onJoinDoctypeInput(event) {
	const txt = event.target.value;
	joinForm.value.target_doctype = txt;
	clearTimeout(joinDtTimer);
	joinDtTimer = setTimeout(async () => {
		joinDtOptions.value = await searchLinks("DocType", txt);
		showJoinDtDropdown.value = joinDtOptions.value.length > 0;
	}, 220);
}

async function onJoinDoctypeFocus() {
	joinDtOptions.value = await searchLinks("DocType", joinForm.value.target_doctype);
	showJoinDtDropdown.value = joinDtOptions.value.length > 0;
}

async function selectJoinDoctype(dt) {
	joinForm.value.target_doctype = dt;
	showJoinDtDropdown.value = false;
	await fetchSchema(dt);
}

function addJoinFilter() {
	joinForm.value.filters.push({ field: "", operator: "=", value_source: "field", value: "" });
}

function removeJoinFilter(index) {
	joinForm.value.filters.splice(index, 1);
}

async function submitJoin() {
	const f = joinForm.value;
	const alias = String(f.alias || "").trim();
	const target = String(f.target_doctype || "").trim();

	if (!FIELDNAME_RE.test(alias)) {
		joinError.value = "Alias geçerli bir tanımlayıcı olmalıdır (harf/rakam/alt çizgi).";
		return;
	}
	if (["doc", "row", "sys", "calc"].includes(alias)) {
		joinError.value = `'${alias}' ayrılmış bir alias adıdır.`;
		return;
	}
	if (joins.value.some((j) => j.alias === alias)) {
		joinError.value = `'${alias}' zaten kullanılıyor.`;
		return;
	}
	if (childTable.value.enabled && alias === (childTable.value.alias || "row")) {
		joinError.value = `'${alias}' aktif alt tablo aliası ile çakışıyor.`;
		return;
	}
	if (!target) {
		joinError.value = "Hedef DocType zorunludur.";
		return;
	}

	let entry;
	if (f.type === "link") {
		if (!f.source_alias || !f.source_field) {
			joinError.value = "Kaynak alias ve Link alanı seçilmelidir.";
			return;
		}
		entry = {
			alias,
			type: "link",
			source_alias: f.source_alias,
			source_field: f.source_field,
			target_doctype: target,
		};
	} else {
		const validFilters = f.filters
			.filter((fl) => String(fl.field || "").trim())
			.map((fl) => ({
				field: String(fl.field).trim(),
				operator: LOOKUP_OPERATORS.includes(fl.operator) ? fl.operator : "=",
				value_source: fl.value_source === "field" ? "field" : "literal",
				value: String(fl.value ?? "").trim(),
			}));
		for (const fl of validFilters) {
			if (!FIELDNAME_RE.test(fl.field)) {
				joinError.value = `Geçersiz filtre alanı: '${fl.field}'.`;
				return;
			}
			if (fl.value_source === "field" && !fl.value.includes(".")) {
				joinError.value = `Alan referansı 'alias.alan' biçiminde olmalıdır ('${fl.value}').`;
				return;
			}
		}
		const limit = Math.max(1, Math.min(100, parseInt(f.limit, 10) || 1));
		entry = {
			alias,
			type: "lookup",
			target_doctype: target,
			filters: validFilters,
			order_by: String(f.order_by || "").trim(),
			limit,
		};
	}

	await fetchSchema(target);
	expandedJoinAliases[alias] = true;
	updateDataSources({ joins: [...joins.value, entry] });
	showJoinModal.value = false;
}

function removeJoin(alias) {
	const nextJoins = joins.value.filter((j) => j.alias !== alias);
	const patch = { joins: nextJoins };
	if (childTable.value.enabled && childTable.value.source_alias === alias) {
		patch.child_table = { enabled: false };
	}
	updateDataSources(patch);
}

// Child table controls
function validateChildTableAlias(rawAlias) {
	const alias = String(rawAlias || "").trim();
	if (!FIELDNAME_RE.test(alias)) {
		return {
			ok: false,
			error: "Alt tablo aliası geçerli bir tanımlayıcı olmalıdır (harf/rakam/alt çizgi).",
		};
	}
	if (["doc", "sys", "calc"].includes(alias)) {
		return { ok: false, error: `'${alias}' ayrılmış bir alias adıdır.` };
	}
	if (joins.value.some((j) => j.alias === alias)) {
		return { ok: false, error: `'${alias}' mevcut bir bağlı tablo tarafından kullanılıyor.` };
	}
	return { ok: true, alias };
}

function toggleChildTable(event) {
	const enabled = Boolean(event?.target?.checked);
	childTableError.value = "";
	if (!enabled) {
		updateDataSources({ child_table: { enabled: false } });
		return;
	}
	const firstTable = childSourceTableFields.value[0]?.fieldname || "";
	if (!firstTable) {
		childTableError.value = "Seçili kaynakta kullanılabilir alt tablo (Table) alanı yok.";
		if (event?.target) {
			event.target.checked = false;
		}
		return;
	}
	const aliasCheck = validateChildTableAlias("row");
	if (!aliasCheck.ok) {
		childTableError.value = aliasCheck.error;
		if (event?.target) {
			event.target.checked = false;
		}
		return;
	}
	updateDataSources({
		child_table: {
			enabled: true,
			source_alias: "doc",
			fieldname: firstTable,
			alias: aliasCheck.alias,
		},
	});
}

function updateChildTable(patch, event) {
	childTableError.value = "";
	const current = {
		enabled: true,
		source_alias: childTable.value.source_alias || "doc",
		fieldname: childTable.value.fieldname || "",
		alias: childTable.value.alias || "row",
		...patch,
	};
	if (Object.prototype.hasOwnProperty.call(patch, "alias")) {
		const aliasCheck = validateChildTableAlias(patch.alias);
		if (!aliasCheck.ok) {
			childTableError.value = aliasCheck.error;
			if (event?.target) {
				event.target.value = childTable.value.alias || "row";
			}
			return;
		}
		current.alias = aliasCheck.alias;
	}
	if (Object.prototype.hasOwnProperty.call(patch, "source_alias")) {
		const found = availableAliases.value.find((item) => item.alias === patch.source_alias);
		const firstTable = found ? schemasByDoctype[found.doctype]?.table_fields?.[0]?.fieldname || "" : "";
		if (!firstTable) {
			childTableError.value = `'${patch.source_alias}' kaynağında kullanılabilir alt tablo (Table) alanı yok.`;
			if (event?.target) {
				event.target.value = childTable.value.source_alias || "doc";
			}
			return;
		}
		current.fieldname = firstTable;
	}
	if (!current.fieldname) {
		childTableError.value = "Geçerli bir alt tablo alanı seçilmelidir.";
		if (event?.target) {
			event.target.value = childTable.value.fieldname || "";
		}
		return;
	}
	updateDataSources({ child_table: current });
}

// Computed field modal
function openComputedModal() {
	computedForm.value = createEmptyComputedForm();
	computedError.value = "";
	showComputedModal.value = true;
}

function submitComputed() {
	const f = computedForm.value;
	const alias = String(f.alias || "").trim();
	if (!FIELDNAME_RE.test(alias)) {
		computedError.value = "Alan adı geçerli bir tanımlayıcı olmalıdır.";
		return;
	}
	if (computedFields.value.some((cf) => cf.alias === alias)) {
		computedError.value = `'${alias}' zaten mevcut.`;
		return;
	}

	const entry = { alias, type: f.type };
	if (f.type === "template") {
		if (!String(f.expression || "").trim()) {
			computedError.value = "Şablon ifadesi boş bırakılamaz.";
			return;
		}
		entry.expression = String(f.expression);
	} else {
		const src = String(f.source_field || "").trim();
		if (!src) {
			computedError.value = "Kaynak alan seçilmelidir.";
			return;
		}
		entry.source_field = src;
		if (f.type === "truncate") {
			entry.length = Math.max(1, parseInt(f.length, 10) || 30);
		}
	}

	updateDataSources({ computed_fields: [...computedFields.value, entry] });
	showComputedModal.value = false;
}

function removeComputed(alias) {
	updateDataSources({
		computed_fields: computedFields.value.filter((cf) => cf.alias !== alias),
	});
}

// Manual variables editor
function addManualVariable() {
	const name = String(manualDraft.value.name || "").trim();
	if (!FIELDNAME_RE.test(name)) {
		manualError.value = "Değişken adı harf veya _ ile başlamalıdır (örn: item_code).";
		return;
	}
	if (manualVariables.value.some((v) => v.name === name)) {
		manualError.value = `'${name}' zaten tanımlı.`;
		return;
	}
	manualError.value = "";
	updateDataSources({
		manual_variables: [
			...manualVariables.value,
			{
				name,
				label: String(manualDraft.value.label || name).trim(),
				sample: manualDraft.value.sample ?? "",
			},
		],
	});
	manualDraft.value = { name: "", label: "", sample: "" };
}

function updateManualVariable(index, patch) {
	const next = manualVariables.value.map((item, idx) =>
		idx === index ? { ...item, ...patch } : item
	);
	updateDataSources({ manual_variables: next });
}

function removeManualVariable(name) {
	updateDataSources({
		manual_variables: manualVariables.value.filter((v) => v.name !== name),
	});
}

function handleDocumentClick(event) {
	if (dtWrapRef.value && !dtWrapRef.value.contains(event.target)) {
		showDoctypeDropdown.value = false;
	}
	if (joinDtWrapRef.value && !joinDtWrapRef.value.contains(event.target)) {
		showJoinDtDropdown.value = false;
	}
}

onMounted(() => {
	document.addEventListener("click", handleDocumentClick);
});

onBeforeUnmount(() => {
	document.removeEventListener("click", handleDocumentClick);
	clearTimeout(dtSearchTimer);
	clearTimeout(joinDtTimer);
});
</script>

<template>
	<div class="zd-ds-panel">
		<!-- Primary Doctype Picker -->
		<div class="zd-ds-section-top">
			<label class="zd-ds-label">Ana DocType</label>
			<div ref="dtWrapRef" class="zd-dt-picker">
				<input
					type="text"
					class="zd-input"
					:value="doctypeInput"
					placeholder="DocType seçin (boş: serbest)..."
					@input="onDoctypeInput"
					@focus="onDoctypeFocus"
					@keydown.enter.prevent="applyPrimaryDoctype(doctypeInput)"
				/>
				<button
					type="button"
					class="zd-btn zd-btn-sm"
					@click="applyPrimaryDoctype(doctypeInput)"
				>
					Uygula
				</button>
				<button
					v-if="primaryDoctype"
					type="button"
					class="zd-btn zd-btn-sm"
					title="Ana DocType temizle"
					@click="applyPrimaryDoctype('')"
				>
					×
				</button>
				<div v-if="showDoctypeDropdown" class="zd-dropdown">
					<button
						v-for="opt in doctypeOptions"
						:key="opt.value"
						type="button"
						class="zd-dropdown-item"
						@click="applyPrimaryDoctype(opt.value)"
					>
						<span>{{ opt.value }}</span>
						<span v-if="opt.description" class="zd-dropdown-desc">{{ opt.description }}</span>
					</button>
				</div>
			</div>
			<p v-if="schemaLoading" class="zd-note">Şema yükleniyor...</p>
			<p v-if="primaryDoctype && schemaErrors[primaryDoctype]" class="zd-error">
				{{ schemaErrors[primaryDoctype] }}
			</p>
		</div>

		<!-- DocType Mode -->
		<template v-if="primaryDoctype">
			<div v-if="state.hasDataSourceJoins.value" class="zd-info-banner">
				Bu veri kaynakları ve <code>doc</code>/bağlantı alanları <code>render_template()</code> ile uyumludur.
			</div>

			<div class="zd-search-box">
				<input
					v-model="fieldSearch"
					type="text"
					class="zd-input zd-input-full"
					placeholder="Alan ara..."
				/>
			</div>

			<!-- 1. Primary doc fields -->
			<section class="zd-tree-group">
				<button type="button" class="zd-tree-header" @click="expanded.doc = !expanded.doc">
					<span>{{ expanded.doc ? "▾" : "▸" }} Ana Kayıt (<code>doc</code>)</span>
					<span class="zd-badge">{{ filterFields(primarySchema?.fields).length }}</span>
				</button>
				<div v-show="expanded.doc" class="zd-tree-list">
					<div
						v-for="field in filterFields(primarySchema?.fields)"
						:key="`doc.${field.fieldname}`"
						class="zd-field-row"
						draggable="true"
						:data-binding="`{data.doc.${field.fieldname}}`"
						@dragstart="
							onFieldDragStart(
								$event,
								`{data.doc.${field.fieldname}}`,
								field.label,
								isBarcodeSuggested(field) ? 'barcode_1d' : 'text'
							)
						"
					>
						<div class="zd-field-info">
							<span class="zd-field-label" :title="field.label">{{ field.label }}</span>
							<span class="zd-field-name">doc.{{ field.fieldname }} · {{ field.fieldtype }}</span>
						</div>
						<div class="zd-field-actions">
							<button
								type="button"
								class="zd-mini-btn"
								title="Metin olarak ekle"
								@click="quickAdd(`{data.doc.${field.fieldname}}`, field.label, 'text')"
							>
								+ Metin
							</button>
							<button
								type="button"
								class="zd-mini-btn"
								title="Barkod olarak ekle"
								@click="quickAdd(`{data.doc.${field.fieldname}}`, field.label, 'barcode_1d')"
							>
								+ Barkod
							</button>
						</div>
					</div>
				</div>
			</section>

			<!-- 2. Joins -->
			<section class="zd-tree-group">
				<div class="zd-tree-header-row">
					<button type="button" class="zd-tree-header" @click="expanded.joins = !expanded.joins">
						<span>{{ expanded.joins ? "▾" : "▸" }} Bağlı Tablolar</span>
						<span class="zd-badge">{{ joins.length }}</span>
					</button>
					<button type="button" class="zd-mini-btn zd-mini-accent" @click="openJoinModal">
						+ Tablo Bağla
					</button>
				</div>

				<div v-show="expanded.joins" class="zd-tree-list">
					<p v-if="joins.length === 0" class="zd-empty-text">Henüz bağlı tablo yok.</p>
					<div v-for="join in joins" :key="join.alias" class="zd-join-block">
						<div class="zd-join-head">
							<button
								type="button"
								class="zd-join-toggle"
								@click="expandedJoinAliases[join.alias] = !expandedJoinAliases[join.alias]"
							>
								<span>{{ expandedJoinAliases[join.alias] ? "▾" : "▸" }} <strong>{{ join.alias }}</strong></span>
								<span class="zd-type-pill">{{ join.type }}</span>
								<span class="zd-muted-inline">{{ join.target_doctype }}</span>
							</button>
							<button
								type="button"
								class="zd-del-btn"
								title="Bağlantıyı kaldır"
								@click="removeJoin(join.alias)"
							>
								×
							</button>
						</div>
						<div v-if="expandedJoinAliases[join.alias]" class="zd-join-fields">
							<div
								v-for="field in filterFields(schemasByDoctype[join.target_doctype]?.fields)"
								:key="`${join.alias}.${field.fieldname}`"
								class="zd-field-row"
								draggable="true"
								:data-binding="`{data.${join.alias}.${field.fieldname}}`"
								@dragstart="
									onFieldDragStart(
										$event,
										`{data.${join.alias}.${field.fieldname}}`,
										field.label,
										isBarcodeSuggested(field) ? 'barcode_1d' : 'text'
									)
								"
							>
								<div class="zd-field-info">
									<span class="zd-field-label">{{ field.label }}</span>
									<span class="zd-field-name">{{ join.alias }}.{{ field.fieldname }}</span>
								</div>
								<div class="zd-field-actions">
									<button
										type="button"
										class="zd-mini-btn"
										@click="quickAdd(`{data.${join.alias}.${field.fieldname}}`, field.label, 'text')"
									>
										+ Metin
									</button>
									<button
										type="button"
										class="zd-mini-btn"
										@click="quickAdd(`{data.${join.alias}.${field.fieldname}}`, field.label, 'barcode_1d')"
									>
										+ Barkod
									</button>
								</div>
							</div>
						</div>
					</div>
				</div>
			</section>

			<!-- 3. Child Table -->
			<section class="zd-tree-group">
				<button type="button" class="zd-tree-header" @click="expanded.child = !expanded.child">
					<span>{{ expanded.child ? "▾" : "▸" }} Alt Tablo (<code>{{ childTable.alias || "row" }}.*</code>)</span>
				</button>
				<div v-show="expanded.child" class="zd-child-box">
					<label class="zd-check-row">
						<input
							type="checkbox"
							:checked="Boolean(childTable.enabled)"
							@change="toggleChildTable($event)"
						/>
						<span>Alt tablo döngüsü etkin</span>
					</label>

					<p v-if="childTableError" class="zd-error">{{ childTableError }}</p>

					<template v-if="childTable.enabled">
						<div class="zd-child-grid">
							<label class="zd-field">
								<span>Kaynak Alias</span>
								<select
									class="zd-select"
									:value="childTable.source_alias || 'doc'"
									@change="updateChildTable({ source_alias: $event.target.value }, $event)"
								>
									<option v-for="item in availableAliases" :key="item.alias" :value="item.alias">
										{{ item.alias }}
									</option>
								</select>
							</label>
							<label class="zd-field">
								<span>Alias</span>
								<input
									type="text"
									class="zd-input"
									:value="childTable.alias || 'row'"
									@change="updateChildTable({ alias: $event.target.value }, $event)"
								/>
							</label>
						</div>
						<label class="zd-field">
							<span>Tablo Alanı</span>
							<select
								class="zd-select"
								:value="childTable.fieldname || ''"
								@change="updateChildTable({ fieldname: $event.target.value }, $event)"
							>
								<option value="" disabled>Tablo seçin...</option>
								<option v-for="tf in childSourceTableFields" :key="tf.fieldname" :value="tf.fieldname">
									{{ tf.label }} ({{ tf.options }})
								</option>
							</select>
						</label>

						<div v-if="childTargetSchema" class="zd-tree-list zd-tree-list-nested">
							<div
								v-for="field in filterFields(childTargetSchema.fields)"
								:key="`${childTable.alias || 'row'}.${field.fieldname}`"
								class="zd-field-row"
								draggable="true"
								:data-binding="`{data.${childTable.alias || 'row'}.${field.fieldname}}`"
								@dragstart="
									onFieldDragStart(
										$event,
										`{data.${childTable.alias || 'row'}.${field.fieldname}}`,
										field.label,
										isBarcodeSuggested(field) ? 'barcode_1d' : 'text'
									)
								"
							>
								<div class="zd-field-info">
									<span class="zd-field-label">{{ field.label }}</span>
									<span class="zd-field-name">{{ childTable.alias || "row" }}.{{ field.fieldname }}</span>
								</div>
								<div class="zd-field-actions">
									<button
										type="button"
										class="zd-mini-btn"
										@click="quickAdd(`{data.${childTable.alias || 'row'}.${field.fieldname}}`, field.label, 'text')"
									>
										+ Metin
									</button>
									<button
										type="button"
										class="zd-mini-btn"
										@click="quickAdd(`{data.${childTable.alias || 'row'}.${field.fieldname}}`, field.label, 'barcode_1d')"
									>
										+ Barkod
									</button>
								</div>
							</div>
						</div>
					</template>
				</div>
			</section>

			<!-- 4. Computed fields -->
			<section class="zd-tree-group">
				<div class="zd-tree-header-row">
					<button type="button" class="zd-tree-header" @click="expanded.computed = !expanded.computed">
						<span>{{ expanded.computed ? "▾" : "▸" }} Hesaplanmış (<code>calc</code>)</span>
						<span class="zd-badge">{{ computedFields.length }}</span>
					</button>
					<button type="button" class="zd-mini-btn zd-mini-accent" @click="openComputedModal">
						+ Hesaplanmış Alan
					</button>
				</div>
				<div v-show="expanded.computed" class="zd-tree-list">
					<p v-if="computedFields.length === 0" class="zd-empty-text">Henüz hesaplanmış alan yok.</p>
					<div
						v-for="cf in computedFields"
						:key="cf.alias"
						class="zd-field-row"
						draggable="true"
						:data-binding="`{data.calc.${cf.alias}}`"
						@dragstart="onFieldDragStart($event, `{data.calc.${cf.alias}}`, cf.alias, 'text')"
					>
						<div class="zd-field-info">
							<span class="zd-field-label">{{ cf.alias }}</span>
							<span class="zd-field-name">calc.{{ cf.alias }} · {{ cf.type }}</span>
						</div>
						<div class="zd-field-actions">
							<button type="button" class="zd-mini-btn" @click="quickAdd(`{data.calc.${cf.alias}}`, cf.alias, 'text')">
								+ Metin
							</button>
							<button type="button" class="zd-mini-btn" @click="quickAdd(`{data.calc.${cf.alias}}`, cf.alias, 'barcode_1d')">
								+ Barkod
							</button>
							<button type="button" class="zd-del-btn" title="Sil" @click="removeComputed(cf.alias)">×</button>
						</div>
					</div>
				</div>
			</section>

			<!-- 5. System fields -->
			<section class="zd-tree-group">
				<button type="button" class="zd-tree-header" @click="expanded.sys = !expanded.sys">
					<span>{{ expanded.sys ? "▾" : "▸" }} Sistem Alanları (<code>sys</code>)</span>
					<span class="zd-badge">{{ filterFields(SYS_FIELDS).length }}</span>
				</button>
				<div v-show="expanded.sys" class="zd-tree-list">
					<div
						v-for="sf in filterFields(SYS_FIELDS)"
						:key="`sys.${sf.fieldname}`"
						class="zd-field-row"
						draggable="true"
						:data-binding="`{data.sys.${sf.fieldname}}`"
						@dragstart="onFieldDragStart($event, `{data.sys.${sf.fieldname}}`, sf.label, 'text')"
					>
						<div class="zd-field-info">
							<span class="zd-field-label">{{ sf.label }}</span>
							<span class="zd-field-name">sys.{{ sf.fieldname }}</span>
						</div>
						<div class="zd-field-actions">
							<button type="button" class="zd-mini-btn" @click="quickAdd(`{data.sys.${sf.fieldname}}`, sf.label, 'text')">
								+ Metin
							</button>
							<button type="button" class="zd-mini-btn" @click="quickAdd(`{data.sys.${sf.fieldname}}`, sf.label, 'barcode_1d')">
								+ Barkod
							</button>
						</div>
					</div>
				</div>
			</section>
		</template>

		<!-- Manual Variables Mode -->
		<template v-else>
			<div class="zd-info-banner">
				Ana DocType boş olduğunda <strong>Serbest Değişkenler</strong> kullanılır.
				<code>{data.&lt;ad&gt;}</code> bağlaması <code>format_data()</code> ile uyumludur.
			</div>

			<div class="zd-manual-section">
				<div class="zd-ds-label">Serbest Değişkenler</div>

				<div class="zd-manual-form">
					<input
						v-model="manualDraft.name"
						type="text"
						class="zd-input"
						placeholder="Değişken adı (ör: item_code)"
					/>
					<input
						v-model="manualDraft.label"
						type="text"
						class="zd-input"
						placeholder="Etiket (ör: Ürün Kodu)"
					/>
					<input
						v-model="manualDraft.sample"
						type="text"
						class="zd-input"
						placeholder="Örnek önizleme değeri"
						@keydown.enter.prevent="addManualVariable"
					/>
					<button type="button" class="zd-btn zd-btn-primary zd-btn-sm" @click="addManualVariable">
						+ Değişken Ekle
					</button>
					<p v-if="manualError" class="zd-error">{{ manualError }}</p>
				</div>

				<div class="zd-tree-list">
					<p v-if="manualVariables.length === 0" class="zd-empty-text">
						Henüz serbest değişken tanımlanmadı.
					</p>
					<div
						v-for="(item, idx) in manualVariables"
						:key="item.name"
						class="zd-manual-card"
						draggable="true"
						:data-binding="`{data.${item.name}}`"
						@dragstart="onFieldDragStart($event, `{data.${item.name}}`, item.label || item.name, 'text')"
					>
						<div class="zd-manual-top">
							<code class="zd-manual-code">&#123;data.{{ item.name }}&#125;</code>
							<button
								type="button"
								class="zd-del-btn"
								title="Değişkeni sil"
								@click="removeManualVariable(item.name)"
							>
								×
							</button>
						</div>
						<div class="zd-manual-inputs">
							<input
								type="text"
								class="zd-input zd-input-sm"
								:value="item.label"
								placeholder="Etiket"
								@change="updateManualVariable(idx, { label: $event.target.value })"
							/>
							<input
								type="text"
								class="zd-input zd-input-sm"
								:value="item.sample"
								placeholder="Örnek değer"
								@change="updateManualVariable(idx, { sample: $event.target.value })"
							/>
						</div>
						<div class="zd-field-actions">
							<button
								type="button"
								class="zd-mini-btn"
								@click="quickAdd(`{data.${item.name}}`, item.label || item.name, 'text')"
							>
								+ Metin
							</button>
							<button
								type="button"
								class="zd-mini-btn"
								@click="quickAdd(`{data.${item.name}}`, item.label || item.name, 'barcode_1d')"
							>
								+ Barkod
							</button>
						</div>
					</div>
				</div>
			</div>
		</template>

		<!-- Join Modal -->
		<div v-if="showJoinModal" class="zd-modal-backdrop" @click.self="showJoinModal = false">
			<div class="zd-modal" role="dialog" aria-modal="true">
				<div class="zd-modal-header">
					<h3>Tablo Bağla</h3>
					<button type="button" class="zd-del-btn" @click="showJoinModal = false">×</button>
				</div>
				<div class="zd-modal-body">
					<div class="zd-modal-2col">
						<label class="zd-field">
							<span>Bağlantı Tipi</span>
							<select v-model="joinForm.type" class="zd-select">
								<option value="link">Link (Tekil Bağlantı)</option>
								<option value="lookup">Lookup (Filtreli Arama)</option>
							</select>
						</label>
						<label class="zd-field">
							<span>Alias *</span>
							<input v-model="joinForm.alias" type="text" class="zd-input" placeholder="ör: item" />
						</label>
					</div>

					<template v-if="joinForm.type === 'link'">
						<div class="zd-modal-2col">
							<label class="zd-field">
								<span>Kaynak Alias</span>
								<select
									class="zd-select"
									:value="joinForm.source_alias"
									@change="onJoinSourceAliasChange($event.target.value)"
								>
									<option v-for="item in availableAliases" :key="item.alias" :value="item.alias">
										{{ item.alias }} ({{ item.doctype }})
									</option>
								</select>
							</label>
							<label class="zd-field">
								<span>Link Alanı</span>
								<select
									class="zd-select"
									:value="joinForm.source_field"
									@change="onJoinSourceFieldChange($event.target.value)"
								>
									<option value="" disabled>Alan seçin...</option>
									<option v-for="lf in joinSourceLinkFields" :key="lf.fieldname" :value="lf.fieldname">
										{{ lf.label }} → {{ lf.options }}
									</option>
								</select>
							</label>
						</div>
					</template>

					<div ref="joinDtWrapRef" class="zd-field zd-rel">
						<span>Hedef DocType *</span>
						<input
							type="text"
							class="zd-input"
							:value="joinForm.target_doctype"
							placeholder="Örn: Item, BOM, Customer"
							@input="onJoinDoctypeInput"
							@focus="onJoinDoctypeFocus"
						/>
						<div v-if="showJoinDtDropdown" class="zd-dropdown zd-dropdown-full">
							<button
								v-for="opt in joinDtOptions"
								:key="opt.value"
								type="button"
								class="zd-dropdown-item"
								@click="selectJoinDoctype(opt.value)"
							>
								<span>{{ opt.value }}</span>
								<span v-if="opt.description" class="zd-dropdown-desc">{{ opt.description }}</span>
							</button>
						</div>
					</div>

					<template v-if="joinForm.type === 'lookup'">
						<div class="zd-filters-box">
							<div class="zd-filters-head">
								<span>Filtreler</span>
								<button type="button" class="zd-mini-btn zd-mini-accent" @click="addJoinFilter">
									+ Filtre
								</button>
							</div>
							<div v-for="(fl, idx) in joinForm.filters" :key="idx" class="zd-filter-row">
								<input
									v-if="joinTargetFields.length === 0"
									v-model="fl.field"
									type="text"
									class="zd-input zd-input-sm"
									placeholder="Alan"
								/>
								<select v-else v-model="fl.field" class="zd-select zd-input-sm">
									<option value="">Alan...</option>
									<option v-for="tf in joinTargetFields" :key="tf.fieldname" :value="tf.fieldname">
										{{ tf.fieldname }}
									</option>
								</select>

								<select v-model="fl.operator" class="zd-select zd-input-sm">
									<option v-for="op in LOOKUP_OPERATORS" :key="op" :value="op">{{ op }}</option>
								</select>

								<select v-model="fl.value_source" class="zd-select zd-input-sm">
									<option value="field">Alan</option>
									<option value="literal">Sabit</option>
								</select>

								<input
									v-model="fl.value"
									type="text"
									class="zd-input zd-input-sm"
									:placeholder="fl.value_source === 'field' ? 'doc.item_code' : 'değer'"
								/>

								<button type="button" class="zd-del-btn" @click="removeJoinFilter(idx)">×</button>
							</div>
						</div>

						<div class="zd-modal-2col">
							<label class="zd-field">
								<span>Sıralama (order_by)</span>
								<input v-model="joinForm.order_by" type="text" class="zd-input" placeholder="modified desc" />
							</label>
							<label class="zd-field">
								<span>Limit (1–100)</span>
								<input v-model.number="joinForm.limit" type="number" min="1" max="100" class="zd-input" />
							</label>
						</div>
					</template>

					<p v-if="joinError" class="zd-error">{{ joinError }}</p>
				</div>
				<div class="zd-modal-footer">
					<button type="button" class="zd-btn" @click="showJoinModal = false">İptal</button>
					<button type="button" class="zd-btn zd-btn-primary" @click="submitJoin">Ekle</button>
				</div>
			</div>
		</div>

		<!-- Computed Field Modal -->
		<div v-if="showComputedModal" class="zd-modal-backdrop" @click.self="showComputedModal = false">
			<div class="zd-modal" role="dialog" aria-modal="true">
				<div class="zd-modal-header">
					<h3>Hesaplanmış Alan</h3>
					<button type="button" class="zd-del-btn" @click="showComputedModal = false">×</button>
				</div>
				<div class="zd-modal-body">
					<label class="zd-field">
						<span>Alan Adı (alias) *</span>
						<input v-model="computedForm.alias" type="text" class="zd-input" placeholder="ör: full_title" />
					</label>
					<label class="zd-field">
						<span>Tip</span>
						<select v-model="computedForm.type" class="zd-select">
							<option v-for="ct in COMPUTED_TYPES" :key="ct.value" :value="ct.value">
								{{ ct.label }}
							</option>
						</select>
					</label>

					<template v-if="computedForm.type === 'template'">
						<label class="zd-field">
							<span>İfade</span>
							<input
								v-model="computedForm.expression"
								type="text"
								class="zd-input"
								placeholder="{doc.item_code} - {doc.item_name}"
							/>
							<span class="zd-helper">
								İfade içinde <code>{doc.alan}</code> veya <code>{alias.alan}</code> sözdizimi kullanılır.
							</span>
						</label>
					</template>
					<template v-else>
						<label class="zd-field">
							<span>Kaynak Alan</span>
							<input
								v-model="computedForm.source_field"
								list="zd-computed-source-list"
								type="text"
								class="zd-input"
								placeholder="ör: doc.qty"
							/>
							<datalist id="zd-computed-source-list">
								<option v-for="opt in allBindablePaths" :key="opt.path" :value="opt.path">
									{{ opt.label }}
								</option>
							</datalist>
						</label>
						<label v-if="computedForm.type === 'truncate'" class="zd-field">
							<span>Maksimum Karakter</span>
							<input v-model.number="computedForm.length" type="number" min="1" max="500" class="zd-input" />
						</label>
					</template>

					<p v-if="computedError" class="zd-error">{{ computedError }}</p>
				</div>
				<div class="zd-modal-footer">
					<button type="button" class="zd-btn" @click="showComputedModal = false">İptal</button>
					<button type="button" class="zd-btn zd-btn-primary" @click="submitComputed">Ekle</button>
				</div>
			</div>
		</div>
	</div>
</template>

<style scoped>
.zd-ds-panel {
	display: flex;
	flex-direction: column;
	gap: 8px;
	padding: 10px;
	color: var(--text-color, #1f272e);
	font-size: 12px;
}

.zd-ds-section-top {
	display: flex;
	flex-direction: column;
	gap: 5px;
}

.zd-ds-label {
	font-size: 11px;
	font-weight: 600;
	text-transform: uppercase;
	letter-spacing: 0.03em;
	color: var(--text-muted, #687178);
}

.zd-dt-picker {
	position: relative;
	display: flex;
	gap: 4px;
}

.zd-dt-picker .zd-input {
	flex: 1;
	min-width: 0;
}

.zd-input,
.zd-select {
	height: 28px;
	padding: 0 7px;
	font-size: 11.5px;
	border-radius: 5px;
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

.zd-input-full {
	width: 100%;
}

.zd-input-sm {
	height: 24px;
	font-size: 11px;
}

.zd-btn {
	height: 28px;
	padding: 0 8px;
	font-size: 11.5px;
	font-weight: 500;
	border-radius: 5px;
	border: 1px solid var(--border-color, #d1d8dd);
	background: var(--card-bg, #ffffff);
	color: var(--text-color, #1f272e);
	cursor: pointer;
}

.zd-btn-sm {
	height: 26px;
}

.zd-btn-primary {
	background: var(--primary, #2490ef);
	border-color: var(--primary, #2490ef);
	color: #ffffff;
}

.zd-info-banner {
	padding: 7px 9px;
	border-radius: 6px;
	font-size: 11px;
	line-height: 1.4;
	background: var(--bg-color, #f4f5f6);
	border: 1px solid var(--border-color, #d1d8dd);
	color: var(--text-muted, #687178);
}

.zd-tree-group {
	border: 1px solid var(--border-color, #d1d8dd);
	border-radius: 6px;
	overflow: hidden;
}

.zd-tree-header-row {
	display: flex;
	align-items: center;
	justify-content: space-between;
	background: var(--bg-color, #f4f5f6);
	padding-right: 6px;
}

.zd-tree-header {
	display: flex;
	align-items: center;
	justify-content: space-between;
	flex: 1;
	width: 100%;
	padding: 6px 8px;
	border: none;
	background: var(--bg-color, #f4f5f6);
	color: var(--text-color, #1f272e);
	font-size: 11.5px;
	font-weight: 600;
	cursor: pointer;
	text-align: left;
}

.zd-badge {
	font-size: 10px;
	padding: 1px 5px;
	border-radius: 10px;
	background: var(--card-bg, #ffffff);
	border: 1px solid var(--border-color, #d1d8dd);
	color: var(--text-muted, #687178);
}

.zd-tree-list {
	display: flex;
	flex-direction: column;
	max-height: 220px;
	overflow-y: auto;
	background: var(--card-bg, #ffffff);
}

.zd-tree-list-nested {
	margin-top: 6px;
	border-top: 1px solid var(--border-color, #d1d8dd);
}

.zd-field-row {
	display: flex;
	flex-direction: column;
	gap: 3px;
	padding: 5px 8px;
	border-top: 1px solid var(--border-color, #edf0f2);
	cursor: grab;
}

.zd-field-row:hover {
	background: var(--control-bg, #f3f4f6);
}

.zd-field-info {
	display: flex;
	flex-direction: column;
	min-width: 0;
}

.zd-field-label {
	font-size: 11.5px;
	font-weight: 500;
	overflow: hidden;
	text-overflow: ellipsis;
	white-space: nowrap;
}

.zd-field-name {
	font-size: 10.5px;
	color: var(--text-muted, #687178);
	overflow: hidden;
	text-overflow: ellipsis;
	white-space: nowrap;
}

.zd-field-actions {
	display: flex;
	align-items: center;
	gap: 4px;
}

.zd-mini-btn {
	height: 20px;
	padding: 0 6px;
	font-size: 10px;
	font-weight: 500;
	border-radius: 4px;
	border: 1px solid var(--border-color, #d1d8dd);
	background: var(--card-bg, #ffffff);
	color: var(--text-color, #1f272e);
	cursor: pointer;
	white-space: nowrap;
}

.zd-mini-btn:hover {
	border-color: var(--primary, #2490ef);
	color: var(--primary, #2490ef);
}

.zd-mini-accent {
	color: var(--primary, #2490ef);
	border-color: var(--primary, #2490ef);
}

.zd-del-btn {
	border: none;
	background: transparent;
	color: var(--text-muted, #687178);
	font-size: 14px;
	line-height: 1;
	cursor: pointer;
	padding: 0 4px;
}

.zd-del-btn:hover {
	color: var(--red-500, #dc3545);
}

.zd-join-block {
	border-top: 1px solid var(--border-color, #d1d8dd);
}

.zd-join-head {
	display: flex;
	align-items: center;
	justify-content: space-between;
	padding: 5px 6px;
	background: var(--control-bg, #f8f9fa);
}

.zd-join-toggle {
	display: flex;
	align-items: center;
	gap: 5px;
	border: none;
	background: transparent;
	color: var(--text-color, #1f272e);
	font-size: 11.5px;
	cursor: pointer;
	padding: 0;
	min-width: 0;
}

.zd-type-pill {
	font-size: 9.5px;
	text-transform: uppercase;
	padding: 1px 4px;
	border-radius: 3px;
	background: var(--card-bg, #ffffff);
	border: 1px solid var(--border-color, #d1d8dd);
	color: var(--text-muted, #687178);
}

.zd-muted-inline {
	font-size: 10.5px;
	color: var(--text-muted, #687178);
	overflow: hidden;
	text-overflow: ellipsis;
	white-space: nowrap;
}

.zd-child-box {
	display: flex;
	flex-direction: column;
	gap: 6px;
	padding: 8px;
	background: var(--card-bg, #ffffff);
}

.zd-check-row {
	display: flex;
	align-items: center;
	gap: 6px;
	margin: 0;
	font-size: 11.5px;
	cursor: pointer;
}

.zd-child-grid {
	display: grid;
	grid-template-columns: 1fr 1fr;
	gap: 6px;
}

.zd-manual-section {
	display: flex;
	flex-direction: column;
	gap: 8px;
}

.zd-manual-form {
	display: flex;
	flex-direction: column;
	gap: 5px;
	padding: 8px;
	border: 1px solid var(--border-color, #d1d8dd);
	border-radius: 6px;
	background: var(--bg-color, #f4f5f6);
}

.zd-manual-card {
	display: flex;
	flex-direction: column;
	gap: 5px;
	padding: 7px 8px;
	border: 1px solid var(--border-color, #d1d8dd);
	border-radius: 6px;
	margin-top: 6px;
	background: var(--card-bg, #ffffff);
	cursor: grab;
}

.zd-manual-top {
	display: flex;
	align-items: center;
	justify-content: space-between;
}

.zd-manual-code {
	font-size: 11px;
}

.zd-manual-inputs {
	display: grid;
	grid-template-columns: 1fr 1fr;
	gap: 4px;
}

.zd-empty-text {
	margin: 0;
	padding: 8px;
	font-size: 11px;
	color: var(--text-muted, #687178);
}

.zd-note {
	margin: 0;
	font-size: 11px;
	color: var(--text-muted, #687178);
}

.zd-error {
	margin: 0;
	font-size: 11px;
	color: var(--red-500, #dc3545);
}

.zd-helper {
	font-size: 10.5px;
	color: var(--text-muted, #687178);
}

.zd-rel {
	position: relative;
}

.zd-dropdown {
	position: absolute;
	top: calc(100% + 2px);
	left: 0;
	min-width: 100%;
	max-height: 200px;
	overflow-y: auto;
	background: var(--card-bg, #ffffff);
	border: 1px solid var(--border-color, #d1d8dd);
	border-radius: 6px;
	box-shadow: 0 8px 20px rgba(0, 0, 0, 0.14);
	z-index: 60;
}

.zd-dropdown-full {
	width: 100%;
}

.zd-dropdown-item {
	display: flex;
	flex-direction: column;
	align-items: flex-start;
	width: 100%;
	padding: 6px 9px;
	border: none;
	background: transparent;
	color: var(--text-color, #1f272e);
	text-align: left;
	cursor: pointer;
	font-size: 11.5px;
}

.zd-dropdown-item:hover {
	background: var(--control-bg, #f3f4f6);
}

.zd-dropdown-desc {
	font-size: 10.5px;
	color: var(--text-muted, #687178);
}

/* Modals */
.zd-modal-backdrop {
	position: fixed;
	inset: 0;
	background: rgba(0, 0, 0, 0.45);
	display: flex;
	align-items: center;
	justify-content: center;
	z-index: 1060;
	padding: 16px;
}

.zd-modal {
	width: 100%;
	max-width: 520px;
	background: var(--card-bg, #ffffff);
	border: 1px solid var(--border-color, #d1d8dd);
	border-radius: 8px;
	box-shadow: 0 16px 40px rgba(0, 0, 0, 0.24);
}

.zd-modal-header {
	display: flex;
	align-items: center;
	justify-content: space-between;
	padding: 11px 15px;
	border-bottom: 1px solid var(--border-color, #d1d8dd);
}

.zd-modal-header h3 {
	margin: 0;
	font-size: 13.5px;
	font-weight: 600;
}

.zd-modal-body {
	display: flex;
	flex-direction: column;
	gap: 10px;
	padding: 14px 15px;
}

.zd-modal-2col {
	display: grid;
	grid-template-columns: 1fr 1fr;
	gap: 10px;
}

.zd-field {
	display: flex;
	flex-direction: column;
	gap: 4px;
	margin: 0;
	font-size: 11.5px;
	color: var(--text-muted, #687178);
}

.zd-filters-box {
	display: flex;
	flex-direction: column;
	gap: 6px;
	padding: 8px;
	border: 1px solid var(--border-color, #d1d8dd);
	border-radius: 6px;
	background: var(--bg-color, #f4f5f6);
}

.zd-filters-head {
	display: flex;
	align-items: center;
	justify-content: space-between;
	font-size: 11.5px;
	font-weight: 600;
}

.zd-filter-row {
	display: grid;
	grid-template-columns: 1.1fr 0.65fr 0.7fr 1.2fr auto;
	gap: 4px;
	align-items: center;
}

.zd-modal-footer {
	display: flex;
	justify-content: flex-end;
	gap: 8px;
	padding: 10px 15px;
	border-top: 1px solid var(--border-color, #d1d8dd);
}
</style>
