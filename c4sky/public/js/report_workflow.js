/* global c4sky */
frappe.provide("c4sky.report_workflow");

(() => {
	if (c4sky.report_workflow.initialized) return;
	const manager = () => frappe.user.has_role("Installation Manager");
	const table = (frm) => frm.doctype === "Inspection Report" ? "technicians" : "installation_team";
	const rewards = (frm) => frm.doctype === "Inspection Report" ? "incentive" : "reward";
	const rows = (frm) => frm.doc[table(frm)] || [];
	const statuses = "Ordered\nOn Way\nIn Progress\nFinished";
	const colors = {Draft: "red", Ordered: "blue", "On Way": "orange", "In Progress": "orange", Finished: "green", Submitted: "green", Cancelled: "red"};
	frappe.listview_settings = frappe.listview_settings || {};
	for (const doctype of ["Inspection Report", "Installation Report"]) {
		frappe.listview_settings[doctype] = {...frappe.listview_settings[doctype], has_indicator_for_draft: true,
			has_indicator_for_cancelled: true, get_indicator(doc) {
				return [__(doc.status || "Draft"), colors[doc.status] || "orange", `status,=,${doc.status || "Draft"}`];
			}};
	}
	// Frappe Date/Datetime validation rejects raw database microseconds before formatting.
	const datetime = (value) => value ? String(value).replace("T", " ").replace(/\.\d+$/, "") : null;
	c4sky.report_workflow.datetime = datetime;

	function saved(frm) {
		if (frm.is_new() || frm.is_dirty()) {
			frappe.msgprint(__("Save the report before changing assignments, rewards or visits."));
			return false;
		}
		return true;
	}

	async function action(frm, method, args) {
		await frappe.call({method: `c4sky.installation_workflow.${method}`,
			args: {report_name: frm.doc.name, report_type: frm.doctype, ...args}, freeze: true});
		await frm.reload_doc();
	}

	function correct_visit(frm) {
		if (!saved(frm)) return;
		let dialog;
		const populate = () => {
			if (!dialog) return;
			const row = rows(frm).find((row) => row.employee === dialog.get_value("employee"));
			if (row) return dialog.set_values({status: row.visit_status,
				departure_at: datetime(row.departure_at), site_start: datetime(row.site_start), site_finish: datetime(row.site_finish)});
		};
		dialog = new frappe.ui.Dialog({title: __("Correct Technician Visit"), fields: [
			{fieldname: "employee", label: __("Technician"), fieldtype: "Select", reqd: 1,
				options: rows(frm).map((row) => ({label: `${row.employee_name || row.employee} (${row.employee})`, value: row.employee})), onchange: populate},
			{fieldname: "status", label: __("Technician Status"), fieldtype: "Select", options: statuses, reqd: 1},
			{fieldname: "departure_at", label: __("Company Departure"), fieldtype: "Datetime"},
			{fieldname: "site_start", label: __("Site Start"), fieldtype: "Datetime"},
			{fieldname: "site_finish", label: __("Site Finish"), fieldtype: "Datetime"},
			{fieldname: "reason", label: __("Reason"), fieldtype: "Small Text", reqd: 1},
		], primary_action_label: __("Apply Correction"), async primary_action(values) {
			await action(frm, "correct_technician", values); dialog.hide();
		}});
		dialog.show();
		if (rows(frm).length) {
			dialog.set_value("employee", rows(frm)[0].employee);
			populate();
		}
	}

	function manage_team(frm) {
		if (!saved(frm)) return;
		const dialog = new frappe.ui.Dialog({title: __("Manage Technicians"), fields: [
			{fieldname: "team", label: __("Assigned Technicians"), fieldtype: "Table",
				data: rows(frm).filter((row) => row.visit_assigned).map((row) => ({employee: row.employee})),
				fields: [{fieldname: "employee", label: __("Technician"), fieldtype: "Link", options: "Employee", in_list_view: 1, reqd: 1,
					get_query: () => ({query: "c4sky.installation_workflow.technician_query", filters: {company: frm.doc.company}})}]},
			{fieldname: "reason", label: __("Reason"), fieldtype: "Small Text", reqd: 1},
		], primary_action_label: __("Update Assignments"), async primary_action(values) {
			await action(frm, "manage_technicians", {employees: values.team.map((row) => row.employee), reason: values.reason}); dialog.hide();
		}});
		dialog.show();
	}

	function review_rewards(frm) {
		if (!saved(frm)) return;
		const dialog = new frappe.ui.Dialog({title: __("Review Rewards"), fields: [
			{fieldname: "rewards", label: __("Technician Rewards"), fieldtype: "Table", cannot_add_rows: true, cannot_delete_rows: true,
				data: rows(frm).map((row) => ({employee: row.employee, visit_assigned: row.visit_assigned, visit_status: row.visit_status, reward: row[rewards(frm)] || 0})),
				fields: [{fieldname: "employee", label: __("Technician"), fieldtype: "Data", read_only: 1, in_list_view: 1},
					{fieldname: "visit_assigned", label: __("Currently Assigned"), fieldtype: "Check", read_only: 1, in_list_view: 1},
					{fieldname: "visit_status", label: __("Visit Status"), fieldtype: "Data", read_only: 1, in_list_view: 1},
					{fieldname: "reward", label: __("Reward"), fieldtype: "Currency", in_list_view: 1, reqd: 1}]},
			{fieldname: "reason", label: __("Reason"), fieldtype: "Small Text", reqd: 1},
		], primary_action_label: __("Save Rewards"), async primary_action(values) {
			await action(frm, "review_rewards", values); dialog.hide();
		}});
		dialog.show();
	}

	function refresh(frm) {
		const is_manager = manager();
		const editable = frm.doc.docstatus === 0;
		frm.set_df_property("status", "hidden", 0);
		frm.set_df_property("status", "read_only", 1);
		frm.set_df_property(table(frm), "read_only", !editable || !!frm.doc.ordered_at || !is_manager);
		frm.set_df_property("review_reason", "read_only", !is_manager || !editable);
		frm.refresh_field("status");
		frm.page?.set_indicator(__(frm.doc.status || "Draft"), colors[frm.doc.status] || "orange");
		if (editable && (!is_manager || frm.doc.status !== "Finished")) frm.page?.set_primary_action(__("Save"), () => frm.save());
		if (!frm.is_new()) frm.add_custom_button(__("Technician Report"), () => frappe.set_route("query-report", "Technician Report", {report_type: frm.doctype, report: frm.doc.name}));
		if (!is_manager || !editable) return;
		if (frm.doc.ordered_at && !rows(frm).some((row) => row.visit_assigned)) {
			frm.set_intro?.(__("No technicians are currently assigned. Assign a team before work or submission."), "orange");
			frm._workflow_empty_intro = true;
		} else if (frm._workflow_empty_intro) {
			frm.set_intro?.("");
			frm._workflow_empty_intro = false;
		}
		if (frm.is_new()) return;
		frm.add_custom_button(__("Review Rewards"), () => review_rewards(frm), __("Manage"));
		if (!frm.doc.ordered_at) {
			frm.add_custom_button(__("Order"), async () => {
				if (!saved(frm)) return;
				await action(frm, "order_report", {});
			});
			return;
		}
		frm.add_custom_button(__("Correct Technician Visit"), () => correct_visit(frm), __("Manage"));
		frm.add_custom_button(__("Manage Technicians"), () => manage_team(frm), __("Manage"));
		frm.add_custom_button(__("Correction History"), () => frappe.set_route("List", "Installation Visit Correction", {report_type: frm.doctype, report: frm.doc.name}), __("Manage"));
		frm.add_custom_button(__("Set Report Status"), () => {
			if (!saved(frm)) return;
			const dialog = new frappe.ui.Dialog({title: __("Set Report Status"), fields: [
				{fieldname: "status", label: __("Status"), fieldtype: "Select", options: "Automatic\n" + statuses, default: frm.doc.status_override ? frm.doc.status : "Automatic", reqd: 1},
				{fieldname: "reason", label: __("Reason"), fieldtype: "Small Text", reqd: 1},
			], primary_action_label: __("Apply"), async primary_action(values) {
				await action(frm, "set_report_status", {...values, status: values.status === "Automatic" ? null : values.status}); dialog.hide();
			}});
			dialog.show();
		}, __("Manage"));
	}
	c4sky.report_workflow.initialized = true;
	for (const doctype of ["Inspection Report", "Installation Report"]) frappe.ui.form.on(doctype, {refresh});
})();
