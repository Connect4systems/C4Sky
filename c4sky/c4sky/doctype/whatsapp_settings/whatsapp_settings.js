(() => {
frappe.ui.form.on("WhatsApp Settings", {
	refresh(frm) {
		if (!frappe.user.has_role("System Manager")) return;
		frm.add_custom_button(__("Fetch Instances"), () => fetch_instances(frm));
		frm.add_custom_button(__("Check Connection"), () => check_connection(frm));
		frm.add_custom_button(__("Send Test Survey"), () => send_test_survey(frm));
		frm.add_custom_button(__("Get Webhook URL"), () => get_webhook_url(frm));
		frm.add_custom_button(__("Message Log"), () => frappe.set_route("List", "WhatsApp Message Log"));
	},
});

const settings_method = "c4sky.c4sky.doctype.whatsapp_settings.whatsapp_settings";
const escape_whatsapp = (value) => frappe.utils.escape_html(String(value ?? ""));

function saved_whatsapp_settings(frm) {
	if (frm.is_dirty()) {
		frappe.msgprint(__("Save WhatsApp Settings before using this action."));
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

async function send_test_survey(frm) {
	if (!saved_whatsapp_settings(frm)) return;
	const dialog = new frappe.ui.Dialog({
		title: __("Send Test Survey"),
		fields: [
			{fieldtype: "HTML", options: `<p>${escape_whatsapp(__("This sends a survey link ONLY to the test number:"))} ${escape_whatsapp(frm.doc.test_mobile_number)}</p>`},
			{fieldname: "installation_note", label: __("Submitted Installation Note"), fieldtype: "Link",
				options: "Installation Note", reqd: 1, get_query: () => ({filters: {docstatus: 1}})},
		],
		primary_action_label: __("Queue Test Survey"),
		async primary_action(values) {
			const { message } = await frappe.call({
				method: "c4sky.whatsapp.messaging.send_test_survey", type: "POST", args: values, freeze: true,
			});
			dialog.hide();
			frappe.set_route("Form", "WhatsApp Message Log", message.message_log);
		},
	});
	dialog.show();
}

async function get_webhook_url(frm) {
	if (!saved_whatsapp_settings(frm)) return;
	const { message: url } = await frappe.call({ method: "c4sky.whatsapp.messaging.get_webhook_url", type: "POST" });
	new frappe.ui.Dialog({
		title: __("Private Webhook URL"),
		fields: [
			{fieldname: "url", fieldtype: "Small Text", label: __("Webhook URL"), read_only: 1, default: url},
			{fieldtype: "HTML", options: `<p>${escape_whatsapp(__("Paste this complete URL into WaPilot Webhook settings. Use POST and the message event only. This URL contains a secret; keep it private."))}</p>`},
		],
	}).show();
}

})();
