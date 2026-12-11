"""One-time reconciliation after fixtures add the common inspection visit fields."""

import frappe

from c4sky.installation_workflow import (
	DURATIONS,
	REPORT_TYPES,
	ROW_FIELDS,
	TIMES,
	append_technician,
	automatic_status,
	close_assignment,
	durations,
	is_manager,
	revoke_access,
	sync_note_totals,
	team_rows,
)

MARKER = "c4sky.workflow_migration.submitted_team_hours_v1"


def backfill_team(doc, logs, employee_lookup):
	"""Preserve corrected times; fill missing summaries from original employee GPS events."""
	original_team = {row.employee for row in team_rows(doc)}
	by_employee = {row.employee: row for row in team_rows(doc)}
	for log in logs:
		employee = log.get("employee")
		if not employee:
			employee = employee_lookup(log.get("captured_by"))
		if not employee:
			continue
		if employee not in by_employee:
			by_employee[employee] = append_technician(doc, {"employee": employee, "visit_assigned": 0})
		row = by_employee[employee]
		field = {"departure": "departure_at", "arrival": "site_start", "completion": "site_finish"}.get(
			log.get("event")
		)
		if field and not row.get(field):
			row.set(field, log.get("recorded_at"))
	for row in team_rows(doc):
		if row.employee in original_team and not row.get("visit_status"):
			row.visit_assigned = 1
		try:
			row.update(durations(row))
		except frappe.ValidationError:
			# An administrator may have deleted a milestone. Do not fabricate its time.
			# Keep the surviving raw events for manager review and start the effective row empty.
			for field in (*TIMES, *DURATIONS):
				row.set(field, None)
			row.manually_corrected = 1
		row.visit_status = (
			"Finished"
			if row.get("site_finish")
			else "In Progress"
			if row.get("site_start")
			else "On Way"
			if row.get("departure_at")
			else "Ordered"
		)
	return doc


def execute():
	if frappe.db.exists("Patch Log", {"patch": MARKER}):
		return
	for report_type in REPORT_TYPES:
		if not frappe.db.has_column(report_type, "ordered_at"):
			return
	affected = {}
	for report_type in REPORT_TYPES:
		for entry in frappe.get_all(report_type, fields=["name", "status", "ordered_at", "docstatus"]):
			doc = frappe.get_doc(report_type, entry.name, for_update=True)
			logs = frappe.get_all(
				"Report Visit Log",
				filters={"report_type": report_type, "report": doc.name},
				fields=["employee", "captured_by", "event", "recorded_at"],
				order_by="recorded_at asc",
			)
			# Untouched legacy reports with no workflow/events remain historical records.
			adopt = bool(
				doc.get("ordered_at")
				or logs
				or (
					doc.docstatus == 0
					and doc.get("status")
					in ("Ordered", "On Way", "In Progress", "Finished", "قيد المعاينة", "مكتملة")
				)
			)
			if not adopt:
				status = "Submitted" if doc.docstatus == 1 else "Cancelled" if doc.docstatus == 2 else "Draft"
				if doc.get("status") != status:
					frappe.db.set_value(report_type, doc.name, "status", status, update_modified=False)
				for share in frappe.get_all(
					"DocShare",
					filters={"share_doctype": report_type, "share_name": doc.name},
					fields=["name", "user", "everyone"],
				):
					if share.everyone or not share.user or not is_manager(share.user):
						frappe.delete_doc(
							"DocShare",
							share.name,
							ignore_permissions=True,
							flags={"ignore_share_permission": True},
						)
				continue
			backfill_team(
				doc,
				logs,
				lambda user: frappe.db.get_value("Employee", {"user_id": user}, "name") if user else None,
			)
			for row in team_rows(doc):
				row.visit_user = row.get("visit_user") or frappe.db.get_value(
					"Employee", row.employee, "user_id"
				)
				row.employee_name = row.get("employee_name") or frappe.db.get_value(
					"Employee", row.employee, "employee_name"
				)
				if not row.visit_user:
					row.visit_assigned = 0
				# Direct database writes bypass Document's numeric default conversion.
				# Missing milestones stay empty; their uncalculated durations persist as zero.
				for field in (*DURATIONS, "visit_assigned", "manually_corrected"):
					if row.get(field) is None:
						row.set(field, 0)
				if row.is_new():
					row.db_insert()
				else:
					frappe.db.set_value(
						row.doctype,
						row.name,
						{field: row.get(field) for field in (*ROW_FIELDS, "employee_name")},
						update_modified=False,
					)
			doc.ordered_at = doc.get("ordered_at") or (logs[0].recorded_at if logs else doc.creation)
			doc.status = (
				"Submitted"
				if doc.docstatus == 1
				else "Cancelled"
				if doc.docstatus == 2
				else doc.status
				if doc.get("status_override")
				else automatic_status(team_rows(doc))
			)
			frappe.db.set_value(
				report_type,
				doc.name,
				{"ordered_at": doc.ordered_at, "status": doc.status},
				update_modified=False,
			)
			# Remove stale or broad shares before granting confirmed team access.
			allowed = {
				row.visit_user
				for row in team_rows(doc)
				if row.get("visit_assigned")
				and row.get("visit_user")
				and doc.docstatus != 2
				and "Installation User" in frappe.get_roles(row.visit_user)
				and frappe.db.get_value("User", row.visit_user, "enabled")
			}
			for share in frappe.get_all(
				"DocShare",
				filters={"share_doctype": report_type, "share_name": doc.name},
				fields=["name", "user", "everyone"],
			):
				if share.everyone or (share.user not in allowed and not is_manager(share.user)):
					frappe.delete_doc(
						"DocShare",
						share.name,
						ignore_permissions=True,
						flags={"ignore_share_permission": True},
					)
			from frappe.share import add_docshare

			for row in team_rows(doc):
				if row.get("visit_user") in allowed:
					add_docshare(
						report_type,
						doc.name,
						user=row.visit_user,
						read=1,
						write=int(doc.docstatus == 0),
						submit=0,
						share=0,
						flags={"ignore_share_permission": True},
						notify=0,
					)
					if row.visit_status == "Finished":
						close_assignment(doc, row.visit_user)
				elif row.get("visit_user"):
					revoke_access(doc, row.visit_user)
			affected[doc.installation_note] = doc
	# Older corrections used only an Installation Report Link.
	for name in frappe.get_all(
		"Installation Visit Correction", filters={"report": ["is", "not set"]}, pluck="name"
	):
		legacy = frappe.db.get_value("Installation Visit Correction", name, "installation_report")
		if legacy:
			frappe.db.set_value(
				"Installation Visit Correction",
				name,
				{"report_type": "Installation Report", "report": legacy},
				update_modified=False,
			)
	for doc in affected.values():
		sync_note_totals(doc)
	frappe.get_doc({"doctype": "Patch Log", "patch": MARKER}).insert(ignore_permissions=True)
