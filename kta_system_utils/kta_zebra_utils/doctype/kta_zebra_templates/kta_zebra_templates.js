// Copyright (c) 2025, Framras AS and contributors
// For license information, please see license.txt

function route_to_designer(template_name) {
	frappe.route_options = { template: template_name };
	frappe.router.push_state(
		`/app/kta_zebra_designer?template=${encodeURIComponent(template_name)}`
	);
}

async function create_copy_and_open_designer(frm) {
	const response = await frappe.call({
		method: "kta_system_utils.kta_zebra_utils.designer_api.create_visual_copy",
		freeze: true,
		freeze_message: __("Görsel kopya şablon oluşturuluyor..."),
		args: {
			source_template_name: frm.doc.name,
		},
	});

	if (response && response.message && response.message.name) {
		route_to_designer(response.message.name);
	}
}

function open_visual_designer(frm) {
	const has_raw_zpl =
		(frm.doc.editor_mode || "Raw ZPL") === "Raw ZPL" &&
		Boolean((frm.doc.zebra_template || "").trim());

	if (!has_raw_zpl) {
		route_to_designer(frm.doc.name);
		return;
	}

	const dialog = new frappe.ui.Dialog({
		title: __("Ham ZPL Şablonu Uyarısı"),
		fields: [
			{
				fieldtype: "HTML",
				options: `<p>${__(
					"Bu şablon şu anda <b>Raw ZPL</b> modunda ve ham ZPL kodu içeriyor. Görsel Editör'de kaydettiğinizde mevcut ham ZPL kodunun üzerine yazılacaktır."
				)}</p>`,
			},
		],
		primary_action_label: __("Kopya Oluşturup Görsel Aç"),
		primary_action() {
			dialog.hide();
			create_copy_and_open_designer(frm);
		},
		secondary_action_label: __("Yine de Aç"),
		secondary_action() {
			dialog.hide();
			route_to_designer(frm.doc.name);
		},
	});
	dialog.show();
}

frappe.ui.form.on("KTA Zebra Templates", {
	refresh(frm) {
		if (!frm.is_new()) {
			const btn = frm.add_custom_button(__("Görsel Editörde Aç"), () => {
				open_visual_designer(frm);
			});
			btn.addClass("btn-primary");
		}
	},
});
