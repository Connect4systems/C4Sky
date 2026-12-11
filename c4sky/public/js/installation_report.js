frappe.ui.form.on("Installation Report", {
	setup(frm) {
		frm.set_query("installation_note", () => ({
			filters: { order_type: ["in", ["تركيبات", "صيانة"]], docstatus: ["!=", 2] },
		}));
		frm.set_query("employee", "installation_team", () => ({
			query: "c4sky.installation_workflow.technician_query",
			filters: { company: frm.doc.company },
		}));
	},
	onload(frm) {
		if (frm.is_new() && !(frm.doc.installation_team || []).length) return frm.trigger("installation_note");
	},
	async installation_note(frm) {
		if (!frm.doc.installation_note || frm.doc.ordered_at || !installation_manager()) return;
		const note = frm.doc.installation_note;
		const generation = (frm._installation_team_fetch || 0) + 1;
		frm._installation_team_fetch = generation;
		const { message } = await frappe.call({
			method: "c4sky.installation_workflow.get_note_team", args: { installation_note: note },
		});
		if (frm.doc.installation_note !== note || frm.doc.ordered_at || generation !== frm._installation_team_fetch) return;
		frm.clear_table("installation_team");
		for (const row of message || []) frm.add_child("installation_team", row);
		frm.refresh_field("installation_team");
	},
	refresh(frm) {
		const manager = installation_manager();
		frm.set_df_property("installation_team", "read_only", !manager || !!frm.doc.ordered_at);
		frm.add_custom_button(__("Technician Report"), () => frappe.set_route("query-report", "Technician Report", {
			installation_report: frm.doc.name,
		}));
		if (!manager || frm.is_new() || frm.doc.docstatus === 2 || frm.doc.status === "Cancelled") return;
		if (!frm.doc.ordered_at) {
			frm.add_custom_button(__("Order"), async () => {
				if (!installation_saved(frm)) return;
				await installation_action(frm, "order_report", {});
			});
			return;
		}
		frm.add_custom_button(__("Correct Technician Visit"), () => correct_installation_visit(frm), __("Manage"));
		frm.add_custom_button(__("Manage Technicians"), () => manage_installation_team(frm), __("Manage"));
		frm.add_custom_button(__("Correction History"), () => frappe.set_route("List", "Installation Visit Correction", {
			installation_report: frm.doc.name,
		}), __("Manage"));
		frm.add_custom_button(__("Set Report Status"), () => {
			if (!installation_saved(frm)) return;
			const dialog = new frappe.ui.Dialog({
				title: __("Set Report Status"), fields: [
					{ fieldname: "status", label: __("Status"), fieldtype: "Select", options: "Automatic\nOrdered\nOn Way\nIn Progress\nFinished", default: frm.doc.status_override ? frm.doc.status : "Automatic", reqd: 1 },
					{ fieldname: "reason", label: __("Reason"), fieldtype: "Small Text", reqd: 1 },
				], primary_action_label: __("Apply"),
				async primary_action(values) {
					await installation_action(frm, "set_report_status", { ...values, status: values.status === "Automatic" ? null : values.status });
					dialog.hide();
				},
			});
			dialog.show();
		}, __("Manage"));
	},
});

function installation_manager() {
	return frappe.user.has_role("Installation Manager");
}

function installation_saved(frm) {
	if (frm.is_new() || frm.is_dirty()) {
		frappe.msgprint(__("Save the report before changing its assignments or visits."));
		return false;
	}
	return true;
}

async function installation_action(frm, method, args) {
	await frappe.call({
		method: `c4sky.installation_workflow.${method}`,
		args: { report_name: frm.doc.name, ...args }, freeze: true,
	});
	await frm.reload_doc();
}

function correct_installation_visit(frm) {
	if (!installation_saved(frm)) return;
	const rows = frm.doc.installation_team || [];
	const dialog = new frappe.ui.Dialog({
		title: __("Correct Technician Visit"),
		fields: [
			{ fieldname: "employee", label: __("Technician"), fieldtype: "Select", options: rows.map((row) => ({ label: `${row.employee_name || row.employee} (${row.employee})`, value: row.employee })), reqd: 1,
				onchange() {
					const row = rows.find((row) => row.employee === dialog.get_value("employee"));
					if (row) dialog.set_values({ status: row.visit_status, departure_at: row.departure_at, site_start: row.site_start, site_finish: row.site_finish });
				} },
			{ fieldname: "status", label: __("Technician Status"), fieldtype: "Select", options: "Ordered\nOn Way\nIn Progress\nFinished", reqd: 1 },
			{ fieldname: "departure_at", label: __("Company Departure"), fieldtype: "Datetime" },
			{ fieldname: "site_start", label: __("Site Start"), fieldtype: "Datetime" },
			{ fieldname: "site_finish", label: __("Site Finish"), fieldtype: "Datetime" },
			{ fieldname: "reason", label: __("Reason"), fieldtype: "Small Text", reqd: 1 },
		], primary_action_label: __("Apply Correction"),
		async primary_action(values) {
			await installation_action(frm, "correct_technician", values);
			dialog.hide();
		},
	});
	dialog.show();
	if (rows.length) dialog.set_value("employee", rows[0].employee);
}

function manage_installation_team(frm) {
	if (!installation_saved(frm)) return;
	const dialog = new frappe.ui.Dialog({
		title: __("Manage Technicians"), fields: [
			{ fieldname: "team", label: __("Assigned Technicians"), fieldtype: "Table", reqd: 1,
				data: (frm.doc.installation_team || []).filter((row) => row.visit_assigned).map((row) => ({ employee: row.employee })),
				fields: [{ fieldname: "employee", label: __("Technician"), fieldtype: "Link", options: "Employee", in_list_view: 1, reqd: 1,
					get_query: () => ({ query: "c4sky.installation_workflow.technician_query", filters: { company: frm.doc.company } }) }],
			},
			{ fieldname: "reason", label: __("Reason"), fieldtype: "Small Text", reqd: 1 },
		], primary_action_label: __("Update Assignments"),
		async primary_action(values) {
			await installation_action(frm, "manage_technicians", { employees: values.team.map((row) => row.employee), reason: values.reason });
			dialog.hide();
		},
	});
	dialog.show();
}
