(() => {
frappe.ui.form.on("WhatsApp Settings", {
	refresh(frm) {
		if (!frappe.user.has_role("System Manager")) return;
		frm.add_custom_button(__("Fetch Instances"), () => fetch_instances(frm));
		frm.add_custom_button(__("Check Connection"), () => check_connection(frm));
	},
});

const settings_method = "c4sky.c4sky.doctype.whatsapp_settings.whatsapp_settings";
const escape_whatsapp = (value) => frappe.utils.escape_html(String(value ?? ""));

function saved_whatsapp_settings(frm) {
	if (frm.is_dirty()) {
		frappe.msgprint(__("Save WhatsApp Settings before checking the connection."));
		return false;
	}
	return true;
}

async function fetch_instances(frm) {
	if (!saved_whatsapp_settings(frm)) return;
	const { message: instances } = await frappe.call({
		method: `${settings_method}.fetch_instances`, freeze: true,
		freeze_message: __("Fetching WhatsApp instances..."),
	});
	if (!instances?.length) {
		frappe.msgprint(__("No API-enabled instances were returned for this token."));
		return;
	}
	const choices = instances.filter((row) => row.instance_uniquename);
	const dialog = new frappe.ui.Dialog({
		title: __("Select WhatsApp Instance"),
		fields: [
			{fieldname: "instances", fieldtype: "HTML", options: `<ul>${instances.map((row) =>
				`<li>${escape_whatsapp(row.instance_name)} — ${escape_whatsapp(row.instance_uniquename)}: ${escape_whatsapp(row.session_status || row.status)}</li>`
			).join("")}</ul>`},
			{fieldname: "instance", label: __("Instance Unique Name"), fieldtype: "Select",
				options: choices.map((row) => row.instance_uniquename), reqd: 1},
		],
		primary_action_label: __("Select"),
		async primary_action(values) {
			await frm.set_value("instance_unique_name", values.instance);
			dialog.hide();
			frappe.msgprint(__("Instance selected. Confirm the connection type and save the settings."));
		},
	});
	dialog.show();
}

async function check_connection(frm) {
	if (!saved_whatsapp_settings(frm)) return;
	const { message: instance } = await frappe.call({
		method: `${settings_method}.check_connection`, freeze: true,
		freeze_message: __("Checking WhatsApp connection..."),
	});
	frappe.msgprint({
		title: __("WhatsApp Connection"),
		message: `${escape_whatsapp(instance.instance_name)} (${escape_whatsapp(instance.instance_uniquename)})<br>` +
			`${__("Connection State")}: ${escape_whatsapp(instance.session_status || instance.status)}<br>` +
			`${__("Subscription")}: ${escape_whatsapp(instance.subscription_status)}`,
	});
}

})();
