frappe.ui.form.on("WhatsApp Message Log", {
	refresh(frm) {
		if (!["Failed", "Paused"].includes(frm.doc.status) || !frappe.user.has_role("System Manager")) return;
		frm.add_custom_button(__("Retry Message"), async () => {
			await frappe.call({method: "c4sky.whatsapp.messaging.retry_message", type: "POST", args: {message_name: frm.doc.name}});
			await frm.reload_doc();
		});
	},
});
