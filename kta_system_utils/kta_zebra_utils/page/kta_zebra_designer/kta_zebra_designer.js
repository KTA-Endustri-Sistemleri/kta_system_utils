// Copyright (c) 2026, KTA Endustri Sistemleri San. ve Tic. Ltd. Sti. and Contributors
// See license.txt

function get_requested_template() {
	const route_template =
		frappe.route_options && typeof frappe.route_options.template === "string"
			? frappe.route_options.template.trim()
			: "";
	if (route_template) {
		delete frappe.route_options.template;
		return route_template;
	}

	const query_params =
		frappe.utils && typeof frappe.utils.get_query_params === "function"
			? frappe.utils.get_query_params() || {}
			: {};
	return typeof query_params.template === "string" ? query_params.template.trim() : "";
}

function apply_fullwidth_styles(wrapper) {
	$(wrapper).find(".page-head").hide();
	$(wrapper)
		.find(".page-body, .content.page-container.no-list-sidebar, .layout-main-section")
		.css({
			width: "100%",
			"max-width": "100%",
			padding: "0",
			margin: "0",
		});

	frappe.dom.set_style(
		`
		[data-page-route="kta_zebra_designer"] .page-head,
		[data-page-route="kta-zebra-designer"] .page-head,
		#page-kta_zebra_designer .page-head,
		#page-kta-zebra-designer .page-head {
			display: none !important;
		}
		[data-page-route="kta_zebra_designer"] .page-body,
		[data-page-route="kta_zebra_designer"] .content.page-container.no-list-sidebar,
		[data-page-route="kta_zebra_designer"] .layout-main-section,
		[data-page-route="kta-zebra-designer"] .page-body,
		[data-page-route="kta-zebra-designer"] .content.page-container.no-list-sidebar,
		[data-page-route="kta-zebra-designer"] .layout-main-section,
		#page-kta_zebra_designer .page-body,
		#page-kta_zebra_designer .content.page-container.no-list-sidebar,
		#page-kta_zebra_designer .layout-main-section,
		#page-kta-zebra-designer .page-body,
		#page-kta-zebra-designer .content.page-container.no-list-sidebar,
		#page-kta-zebra-designer .layout-main-section {
			width: 100% !important;
			max-width: 100% !important;
			padding: 0 !important;
			margin: 0 !important;
		}
		`,
		"kta-zebra-designer-fullwidth"
	);
}

function unmount_vue(wrapper) {
	if (wrapper.__kta_zebra_designer_controller__) {
		wrapper.__kta_zebra_designer_controller__.setActive?.(false);
		wrapper.__kta_zebra_designer_controller__ = null;
	}
	if (wrapper.__kta_zebra_designer_vue_app__) {
		wrapper.__kta_zebra_designer_vue_app__.unmount?.();
		wrapper.__kta_zebra_designer_vue_app__ = null;
	}
}

async function load_vue(wrapper, template_name) {
	const $parent = $(wrapper).find(".layout-main-section");
	const requested = typeof template_name === "string" ? template_name : get_requested_template();
	const seq = (wrapper.__kta_zebra_designer_load_seq__ || 0) + 1;
	wrapper.__kta_zebra_designer_load_seq__ = seq;
	wrapper.__kta_zebra_designer_template__ = requested;
	wrapper.__kta_zebra_designer_loading__ = true;

	unmount_vue(wrapper);
	$parent.empty();

	try {
		await frappe.require("zebra-designer.bundle.js");
		if (wrapper.__kta_zebra_designer_load_seq__ !== seq) {
			return;
		}
		const setup_fn = frappe.ui && frappe.ui.setup_zebra_designer_vue;
		if (typeof setup_fn === "function") {
			wrapper.__kta_zebra_designer_vue_app__ = setup_fn($parent, requested, {
				onTemplateChange(name) {
					wrapper.__kta_zebra_designer_template__ = typeof name === "string" ? name.trim() : "";
				},
				onRegisterController(ctrl) {
					wrapper.__kta_zebra_designer_controller__ = ctrl || null;
					ctrl?.setActive?.(wrapper.__kta_zebra_designer_page_active__ !== false);
				},
			});
		}
	} finally {
		if (wrapper.__kta_zebra_designer_load_seq__ === seq) {
			wrapper.__kta_zebra_designer_loading__ = false;
		}
	}
}

frappe.pages["kta_zebra_designer"].on_page_load = function (wrapper) {
	frappe.ui.make_app_page({
		parent: wrapper,
		title: __("KTA Zebra Designer"),
		single_column: true,
	});

	wrapper.__kta_zebra_designer_page_active__ = true;
	apply_fullwidth_styles(wrapper);

	const initial_template = get_requested_template();

	if (frappe.boot && frappe.boot.developer_mode) {
		if (!Array.isArray(frappe.hot_update)) {
			frappe.hot_update = [];
		}
		frappe.hot_update.push(() => load_vue(wrapper, wrapper.__kta_zebra_designer_template__ || ""));
	}

	load_vue(wrapper, initial_template);
};

frappe.pages["kta_zebra_designer"].on_page_show = function (wrapper) {
	wrapper.__kta_zebra_designer_page_active__ = true;
	apply_fullwidth_styles(wrapper);

	const next_template = get_requested_template();
	const current_template = wrapper.__kta_zebra_designer_template__ || "";
	const ctrl = wrapper.__kta_zebra_designer_controller__;

	if (wrapper.__kta_zebra_designer_loading__) {
		if (next_template && next_template !== current_template) {
			load_vue(wrapper, next_template);
		}
		return;
	}
	if (!wrapper.__kta_zebra_designer_vue_app__) {
		load_vue(wrapper, next_template);
		return;
	}
	if (next_template !== current_template) {
		if (next_template) {
			load_vue(wrapper, next_template);
			return;
		}
		if (!ctrl?.isDirty?.()) {
			load_vue(wrapper, "");
			return;
		}
		const active_name = ctrl?.getTemplateName?.() || current_template;
		if (active_name && !ctrl?.isNew?.() && typeof window.history?.replaceState === "function") {
			window.history.replaceState(
				null,
				"",
				`/app/kta_zebra_designer?template=${encodeURIComponent(active_name)}`
			);
		}
	}

	ctrl?.setActive?.(true);
};

frappe.pages["kta_zebra_designer"].on_page_hide = function (wrapper) {
	wrapper.__kta_zebra_designer_page_active__ = false;
	wrapper.__kta_zebra_designer_controller__?.setActive?.(false);
};
