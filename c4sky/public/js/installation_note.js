frappe.ui.form.on("Installation Note", {
	refresh(frm) {
		frm.fields_dict?.installation_team_table?.grid?.update_docfield_property("reward", "read_only", 1);
		frm.toggle_reqd("items", frm.doc.order_type !== "معاينة");
		update_report_actions(frm);
		refresh_technician_history(frm);
		refresh_customer_survey_actions(frm);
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

function refresh_customer_survey_actions(frm) {
	const group = __("Customer Feedback");
	for (const label of ["Create Survey Link", "View Customer Feedback", "WhatsApp Status"]) {
		frm.remove_custom_button(__(label), group);
	}
	if (frm.is_new() || !["Installation Manager", "System Manager"].some((role) => frappe.user?.has_role(role))) return;
	const escape = (value) => frappe.utils.escape_html(String(value ?? ""));
	const method = "c4sky.customer_survey";
	frm.add_custom_button(__("WhatsApp Status"), async () => {
		const { message: rows } = await frappe.call({method: "c4sky.whatsapp.messaging.delivery_status", args: {installation_note: frm.doc.name}});
		frappe.msgprint({title: __("WhatsApp Status"), wide: true,
			message: rows?.length ? `<table class="table table-bordered"><thead><tr>${["Purpose", "Recipient", "Status", "Attempts", "Error"].map((label) => `<th>${escape(__(label))}</th>`).join("")}</tr></thead><tbody>${rows.map((row) =>
				`<tr>${[__(row.purpose), row.recipient, __(row.status), row.attempts, row.last_error].map((value) => `<td>${escape(value)}</td>`).join("")}</tr>`
			).join("")}</tbody></table><p>${escape(__("Provider Queued means accepted by WaPilot, not confirmed delivery."))}</p>` : escape(__("No WhatsApp messages recorded for this note.")),
		});
	}, group);
	if (frm.doc.docstatus === 1) {
		frm.add_custom_button(__("Create Survey Link"), async () => {
			if (frm.is_dirty()) {
				frappe.msgprint(__("Save the Installation Note first."));
				return;
			}
			const { message } = await frappe.call({
				method: `${method}.create_invitation`, type: "POST",
				args: { installation_note: frm.doc.name }, freeze: true,
			});
			if (message.status === "completed") {
				frappe.msgprint(__("Feedback has already been received. Use View Customer Feedback."));
				return;
			}
			const dialog = new frappe.ui.Dialog({
				title: __("Private Survey Link"), fields: [
					{fieldname: "url", label: __("Survey Link"), fieldtype: "Small Text", read_only: 1, default: message.url},
					{fieldname: "expires", label: __("Expires At"), fieldtype: "Datetime", read_only: 1, default: message.expires_at},
					{fieldtype: "HTML", options: `<p>${escape(__("Copy this link for the customer. No WhatsApp message has been sent."))}</p>`},
				],
			});
			dialog.show();
		}, group);
	}
	frm.add_custom_button(__("View Customer Feedback"), async () => {
		const { message: result } = await frappe.call({
			method: `${method}.get_result`, args: { installation_note: frm.doc.name },
		});
		if (!result) {
			frappe.msgprint(__("No customer feedback has been received for this invitation."));
			return;
		}
		const labels = {
			completed_by: __("Completed By"), department: __("Department"),
			improve_our_performance: __("Suggested Improvements"), comments: __("Comments"),
			defects: __("Defects at Handover"), select_1: __("Would Use Our Services Again"),
		};
		frappe.msgprint({
			title: __("Customer Feedback"), wide: true,
			message: `<p>${escape(result.name)} — ${escape(result.date)}</p>` +
				`<table class="table table-bordered"><tbody>${result.ratings.map((row) =>
					`<tr><th>${escape(row.label)}</th><td>${escape(row.value)} / 5</td></tr>`
				).join("")}</tbody></table>` + Object.entries(result.answers).map(([key, value]) =>
					`<p><strong>${escape(labels[key] || key)}</strong><br><span style="white-space:pre-wrap">${escape(value || "—")}</span></p>`
				).join(""),
		});
	}, group);
}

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
