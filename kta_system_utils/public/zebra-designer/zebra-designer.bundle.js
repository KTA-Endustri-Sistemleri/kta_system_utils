// Copyright (c) 2026, KTA Endustri Sistemleri San. ve Tic. Ltd. Sti. and Contributors
// See license.txt

import { createApp } from "vue";
import App from "./App.vue";

function setup_zebra_designer_vue($wrapper, initialTemplateName = "", options = {}) {
	const mountTarget = $wrapper && typeof $wrapper.get === "function" ? $wrapper.get(0) : $wrapper;
	if (!mountTarget) {
		return null;
	}

	const app = createApp(App, {
		initialTemplateName: initialTemplateName || "",
		onTemplateChange:
			typeof options?.onTemplateChange === "function" ? options.onTemplateChange : null,
		onRegisterController:
			typeof options?.onRegisterController === "function" ? options.onRegisterController : null,
	});
	app.mount(mountTarget);
	return app;
}

if (typeof window !== "undefined") {
	window.frappe = window.frappe || {};
	window.frappe.ui = window.frappe.ui || {};
	window.frappe.ui.setup_zebra_designer_vue = setup_zebra_designer_vue;
}

export default setup_zebra_designer_vue;
