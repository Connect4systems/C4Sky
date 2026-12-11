frappe.ui.form.on("Installation Note", {
	refresh(frm) {
		frm.toggle_reqd("items", frm.doc.order_type !== "معاينة");
		update_report_actions(frm);
	},
	onload(frm) {
		if (frm.is_new()) return apply_order_type_item(frm);
	},
	order_type(frm) {
		frm.toggle_reqd("items", frm.doc.order_type !== "معاينة");
		update_report_actions(frm);
		return apply_order_type_item(frm);
	},
	custom_insptype: update_report_actions,
});

async function apply_order_type_item(frm) {
	const defaults = { "صيانة": "Maint1", "تركيبات": "S1" };
	const order_type = frm.doc.order_type;
	const code = defaults[order_type];
	if (!code || frm.doc.docstatus !== 0) return;
	if ((frm.doc.items || []).some((row) => row.item_code === code)) return;
	const { message } = await frappe.call({
		method: "c4sky.installation.get_order_type_item",
		args: { order_type },
	});
	if (frm.doc.order_type !== order_type || frm.doc.docstatus !== 0 || !message) return;
	const rows = frm.doc.items || [];
	if (rows.some((row) => row.item_code === code)) return;
	const references = ["sales_order_item", "prevdoc_detail_docname", "prevdoc_docname", "serial_no", "serial_and_batch_bundle"];
	const row = rows.find((item) =>
		(!item.item_code || Object.values(defaults).includes(item.item_code)) &&
		!references.some((field) => item[field])
	) || frm.add_child("items", { qty: 1, rate: 0, amount: 0 });
	await frappe.model.set_value(row.doctype, row.name, { ...message, qty: row.qty || 1 });
	for (const item of frm.doc.items || []) item.amount = (item.qty || 0) * (item.rate || 0);
	await frm.set_value({
		total_qty: (frm.doc.items || []).reduce((sum, item) => sum + (item.qty || 0), 0),
		total_amount: (frm.doc.items || []).reduce((sum, item) => sum + (item.amount || 0), 0),
	});
	frm.refresh_field("items");
}

function update_report_actions(frm) {
	// Run after the site's fixture scripts have added their existing buttons.
	frappe.after_ajax(() => {
		frm.remove_custom_button(__("Checkin"), __("Create"));
		frm.remove_custom_button(__("Project Attendance"), __("Create"));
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
			if (inspection) {
				frappe.model.open_mapped_doc({
					method: "c4sky.inspection.make_inspection_report",
					frm,
				});
				return;
			}
			frappe.new_doc(target, {
				installation_note: frm.doc.name,
			});
		}, __("Create"));
	});
}
