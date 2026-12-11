frappe.ui.form.on("Inspection Report", {
	refresh(frm) {
		frm.set_df_property("status", "hidden", 0);
		frm.set_df_property("status", "read_only", !frappe.user.has_role("Installation Manager") || frm.doc.docstatus !== 0);
		frm.refresh_field("status");
		const colors = { Draft: "red", Ordered: "blue", "On Way": "orange", "In Progress": "orange", Finished: "green", Submitted: "green" };
		frm.page?.set_indicator(__(frm.doc.status || "Draft"), colors[frm.doc.status] || "orange");
		if (frm.doc.docstatus === 0 && !["Finished", "مكتملة"].includes(frm.doc.status)) {
			frm.page?.set_primary_action(__("Save"), () => frm.save());
		}
		if (frappe.user.has_role("Installation Manager") && frm.doc.docstatus === 0 && [undefined, "", "Draft", "مسودة"].includes(frm.doc.status)) {
			frm.add_custom_button(__("Order"), async () => {
				if (frm.is_new() || frm.is_dirty()) await frm.save();
				await frappe.call({
					method: "c4sky.inspection.order_inspection_report",
					args: { report_name: frm.doc.name }, freeze: true,
				});
				await frm.reload_doc();
			});
		}
	},
	setup(frm) {
		frm.set_query("installation_note", () => ({
			filters: { order_type: "معاينة", docstatus: ["!=", 2] },
		}));
	},
	onload(frm) {
		frm._inspection_source = frm.doc.installation_note;
		frm._inspection_type = frm.doc.inspection_type;
		const empty_draft = !(frm.doc.technicians || []).length && ["Draft", "مسودة"].includes(frm.doc.status);
		if ((frm.is_new() || empty_draft) && frm.doc.installation_note) {
			return frm.trigger("installation_note");
		}
	},
	async installation_note(frm) {
		if (!frm.doc.installation_note) {
			await frm.set_value({ inspection_type: "", customer: "", customer_name: "", mobile: "",
				customer_address: "", address_display: "", company: "" });
			return;
		}
		const source = frm.doc.installation_note;
		const { message } = await frappe.call({
			method: "c4sky.inspection.get_inspection_details",
			args: { installation_note: source },
		});
		if (frm.doc.installation_note !== source) return;
		const previous_type = frm.doc.inspection_type || frm._inspection_type;
		if (previous_type && previous_type !== message.inspection_type) {
			const tables = ["gate_items", "shutter_items", "camera_items", "cable_items", "accessory_items", "general_items"];
			const camera_details = ["recorder_type", "recorder_qty", "network_provider"].some((field) => frm.doc[field]);
			if (camera_details || tables.some((field) => (frm.doc[field] || []).length)) {
				frappe.msgprint(__("Remove existing inspection details before choosing a different inspection type."));
				await frm.set_value("installation_note", frm._inspection_source || "");
				return;
			}
		}
		const { technicians, ...details } = message;
		await frm.set_value(details);
		if (technicians && (!(frm.doc.technicians || []).length || (frm.is_new() && frm._inspection_source !== source))) {
			await frm.set_value("technicians", technicians);
		}
		frm._inspection_source = source;
		frm._inspection_type = message.inspection_type;
	},
});
