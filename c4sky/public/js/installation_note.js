frappe.ui.form.on("Installation Note", {
	refresh(frm) {
		frm.fields_dict?.installation_team_table?.grid?.update_docfield_property("reward", "read_only", 1);
		frm.toggle_reqd("items", frm.doc.order_type !== "معاينة");
		update_report_actions(frm);
		refresh_technician_history(frm);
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

async function refresh_technician_history(frm) {
	const wrapper = frm.fields_dict?.technician_visit_history?.$wrapper;
	if (!wrapper || frm.is_new()) return;
	if (!frappe.user.has_role("Installation Manager") && !frappe.user.has_role("Installation User")) return;
	const name = frm.doc.name;
	const { message } = await frappe.call({
		method: "c4sky.installation_workflow.get_note_visits", args: { installation_note: name },
	});
	if (frm.doc.name !== name) return;
	const escape = (value) => frappe.utils.escape_html(String(value ?? ""));
	const date = (value) => value ? frappe.datetime.str_to_user(value) : "—";
	const rows = message.rows || [];
	wrapper.html(`<h5>${escape(__("Technician Visit History"))}</h5>
		<div class="table-responsive"><table class="table table-bordered"><thead><tr>
		${["Technician", "Report", "Status", "Company Departure", "Site Start", "Site Finish", "Working Hours", "Travel Time (hours)", "Total Time (hours)", "Reward", "Submitted"].map((label) => `<th>${escape(__(label))}</th>`).join("")}
		</tr></thead><tbody>${rows.map((row) => `<tr>
		<td>${escape(row.employee_name || row.employee)}</td><td><a href="/app/${row.report_type.toLowerCase().replaceAll(" ", "-")}/${encodeURIComponent(row.report)}">${escape(row.report)}</a></td>
		<td>${escape(__(row.visit_status))}${row.manually_corrected ? ` (${escape(__("Corrected"))})` : ""}</td>
		${[row.departure_at, row.site_start, row.site_finish].map((value) => `<td>${escape(date(value))}</td>`).join("")}
		${[row.working_hours, row.travel_time, row.total_time, row.reward].map((value) => `<td>${escape(value ?? "—")}</td>`).join("")}
		<td>${escape(__(row.submitted ? "Yes" : "No"))}</td></tr>`).join("")}</tbody></table></div>
		<p>${escape(__("Visit history is live. Team hours and rewards include submitted reports only."))}</p>
		<h6>${escape(__("Original GPS Captures"))}</h6>${(message.logs || []).map((log) => {
			const coordinates = `${Number(log.latitude)},${Number(log.longitude)}`;
			return `<p>${escape(log.employee)} · ${escape(log.report)} · ${escape(__(log.event))} · ${escape(date(log.recorded_at))} · <a href="https://www.google.com/maps?q=${encodeURIComponent(coordinates)}" target="_blank" rel="noopener noreferrer">${escape(__("Open Location"))}</a> (±${escape(log.accuracy)} m)</p>`;
		}).join("")}`);
}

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
