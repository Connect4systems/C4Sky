frappe.ui.form.on("WhatsApp Message Log", {
	refresh(frm) {
		if (frm.doc.provider_message_id && frappe.user.has_role("System Manager")) {
			frm.add_custom_button(__("Refresh Delivery Status"), async () => {
				await frappe.call({method: "c4sky.whatsapp.tracking.refresh_status", type: "POST",
					args: {message_name: frm.doc.name}, freeze: true, freeze_message: __("Checking provider status...")});
				await frm.reload_doc();
			});
		}
		if (!["Failed", "Paused"].includes(frm.doc.status) || !frappe.user.has_role("System Manager")) return;
		frm.add_custom_button(__("Retry Message"), async () => {
			await frappe.call({method: "c4sky.whatsapp.messaging.retry_message", type: "POST", args: {message_name: frm.doc.name}});
			await frm.reload_doc();
		});
	},
});
