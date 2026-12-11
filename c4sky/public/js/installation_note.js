frappe.ui.form.on("Installation Note", {
	refresh: update_report_actions,
	order_type: update_report_actions,
	custom_insptype: update_report_actions,
});

function update_report_actions(frm) {
	// Run after the site's fixture scripts have added their existing buttons.
	frappe.after_ajax(() => {
		frm.remove_custom_button(__("Installation Report"), __("Create"));
		frm.remove_custom_button(__("Inspection Report"), __("Create"));
		frm.toggle_display("custom_insptype", frm.doc.order_type === "معاينة");
		if (frm.is_new() || frm.doc.docstatus === 2) return;
		const inspection = frm.doc.order_type === "معاينة";
		if (!inspection && !["تركيبات", "صيانة"].includes(frm.doc.order_type)) return;
		const target = inspection ? "Inspection Report" : "Installation Report";
		if (!frappe.model.can_create(target)) return;
		frm.add_custom_button(__(target), () => {
			if (frm.is_dirty()) {
				frappe.msgprint(__("Please save the Installation Note before creating a report."));
				return;
			}
			if (inspection && !frm.doc.custom_insptype) {
				frappe.msgprint(__("Please select an inspection type first."));
				return;
			}
			frappe.new_doc(target, {
				installation_note: frm.doc.name,
				...(inspection ? { inspection_type: frm.doc.custom_insptype } : {}),
			});
		}, __("Create"));
	});
}
