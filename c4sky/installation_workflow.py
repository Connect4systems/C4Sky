"""Confirmed installation teams, employee visit summaries and audited corrections."""

import hashlib
import json
from contextlib import contextmanager
from contextvars import ContextVar

import frappe
from frappe import _
from frappe.utils import get_datetime, now_datetime

REPORT = "Installation Report"
TEAM = "Payroll Employee Detail"
STATUSES = ("Ordered", "On Way", "In Progress", "Finished")
TIMES = ("departure_at", "site_start", "site_finish")
DURATIONS = ("working_hours", "travel_time", "total_time")
ROW_FIELDS = ("visit_user", "visit_assigned", "visit_status", *TIMES, *DURATIONS, "manually_corrected")
CONTROL_FIELDS = ("ordered_at", "status", "status_override")
_updating = ContextVar("c4sky_installation_update", default=False)


@contextmanager
def updating():
	token = _updating.set(True)
	try:
		yield
	finally:
		_updating.reset(token)


def is_manager(user=None):
	return "Installation Manager" in frappe.get_roles(user or frappe.session.user)


def require_manager():
	if not is_manager():
		frappe.throw(_("Installation Manager role is required."), frappe.PermissionError)


def employee_details(employee, company=None):
	doc = frappe.get_doc("Employee", employee)
	user = doc.get("user_id")
	if (
		doc.get("status") != "Active"
		or (company and doc.get("company") != company)
		or not user
		or not frappe.db.get_value("User", user, "enabled")
		or "Installation User" not in frappe.get_roles(user)
	):
		frappe.throw(
			_(
				"Employee {0} must be active, belong to the report company and have an enabled user with Installation User role."
			).format(employee)
		)
	return {"employee": employee, "employee_name": doc.employee_name, "visit_user": user}


@frappe.whitelist()
@frappe.validate_and_sanitize_search_inputs
def technician_query(doctype, txt, searchfield, start, page_len, filters):
	"""One role filter for team selection and the Technician Report employee filter."""
	roles = frappe.get_roles()
	if not ({"Installation Manager", "Installation User"} & set(roles)):
		frappe.throw(_("Installation access is required."), frappe.PermissionError)
	filters = frappe.parse_json(filters) if isinstance(filters, str) else (filters or {})
	conditions = ""
	values = {"txt": f"%{txt}%", "start": start, "limit": page_len}
	if filters.get("company"):
		conditions += " and e.company = %(company)s"
		values["company"] = filters["company"]
	if not is_manager():
		conditions += " and e.user_id = %(user)s"
		values["user"] = frappe.session.user
	return frappe.db.sql(
		"""select distinct e.name, e.employee_name from `tabEmployee` e
		inner join `tabUser` u on u.name=e.user_id and u.enabled=1
		inner join `tabHas Role` r on r.parent=u.name and r.parenttype='User'
		where e.status='Active' and r.role='Installation User'
		and (e.name like %(txt)s or e.employee_name like %(txt)s)"""
		+ conditions
		+ " order by e.employee_name, e.name limit %(limit)s offset %(start)s",
		values,
	)


@frappe.whitelist()
def get_note_team(installation_note):
	require_manager()
	from c4sky.inspection import get_source

	note = get_source(installation_note, REPORT)
	seen = set()
	team = []
	for row in note.get("installation_team_table") or []:
		if row.get("employee") and row.employee not in seen:
			# Validate on Order so an invalid source employee remains visible for review.
			team.append({"employee": row.employee, "employee_name": row.get("employee_name")})
			seen.add(row.employee)
	return team


def durations(row):
	departure, start, finish = [get_datetime(row.get(field)) if row.get(field) else None for field in TIMES]
	if (start and not departure) or (finish and not start):
		frappe.throw(_("Record departure, site start and site finish in order."))
	if (departure and start and start < departure) or (start and finish and finish < start):
		frappe.throw(_("Departure must be before site start, and site start before site finish."))

	def hours(a, b):
		return (b - a).total_seconds() / 3600 if a is not None and b is not None else None

	return dict(
		zip(DURATIONS, (hours(start, finish), hours(departure, start), hours(departure, finish)), strict=True)
	)


def validate_row(row):
	status = row.get("visit_status")
	if status not in STATUSES:
		frappe.throw(_("Invalid technician status."))
	row.update(durations(row))
	required = {"Ordered": (), "On Way": TIMES[:1], "In Progress": TIMES[:2], "Finished": TIMES}
	if any(not row.get(field) for field in required[status]):
		frappe.throw(_("The selected technician status requires its visit timestamps."))
	# An earlier status must not leave later events populated.
	if any(row.get(field) for field in TIMES[len(required[status]) :]):
		frappe.throw(_("Clear later timestamps when moving a technician to an earlier status."))


def automatic_status(rows):
	active = [row for row in rows if row.get("visit_assigned")]
	if active and all(row.get("visit_status") == "Finished" for row in active):
		return "Finished"
	if any(row.get("visit_status") in ("In Progress", "Finished") for row in active):
		return "In Progress"
	if any(row.get("visit_status") == "On Way" for row in active):
		return "On Way"
	return "Ordered"


def validate_report(doc, method=None):
	previous = doc.get_doc_before_save()
	if previous and previous.get("installation_note") != doc.get("installation_note"):
		frappe.throw(_("Create a new report to use a different Installation Note."))
	if not previous and not _updating.get():
		require_manager()
		if not doc.get("installation_team"):
			for values in get_note_team(doc.installation_note):
				doc.append("installation_team", values)
	seen = set()
	for row in doc.get("installation_team") or []:
		if not row.get("employee") or row.employee in seen:
			frappe.throw(_("Select each technician Employee once."))
		seen.add(row.employee)
	if not _updating.get():
		old_rows = (
			{row.employee: row for row in (previous.get("installation_team") or [])} if previous else {}
		)
		new_rows = {row.employee: row for row in doc.get("installation_team") or []}
		if previous and previous.get("ordered_at"):
			if set(old_rows) != set(new_rows):
				frappe.throw(_("Use Manage Technicians to change an ordered team."))
		elif not is_manager() and set(old_rows) != set(new_rows):
			frappe.throw(_("Only an Installation Manager can change the team."), frappe.PermissionError)
		for employee, row in new_rows.items():
			old = old_rows.get(employee)
			for field in ROW_FIELDS:
				# Reapply server values: read-only fields cannot be supplied through document APIs.
				row.set(field, old.get(field) if old else None)
		for field in CONTROL_FIELDS:
			doc.set(field, previous.get(field) if previous else ("Draft" if field == "status" else None))
	if doc.get("ordered_at"):
		for row in doc.get("installation_team") or []:
			if row.get("visit_status"):
				validate_row(row)
		if not doc.get("status_override"):
			doc.status = automatic_status(doc.get("installation_team") or [])


def locked_report(name):
	note = frappe.db.get_value(REPORT, name, "installation_note")
	if note:
		# Lock the shared note before the report to serialize its technicians' totals.
		frappe.db.sql("select name from `tabInstallation Note` where name=%s for update", (note,))
	if not frappe.db.sql("select name from `tabInstallation Report` where name=%s for update", (name,)):
		frappe.throw(_("Installation Report not found."))
	doc = frappe.get_doc(REPORT, name, for_update=True)
	doc.check_permission("read")
	if doc.docstatus == 2 or doc.get("status") == "Cancelled":
		frappe.throw(_("Cannot change a cancelled report."))
	return doc


def save_report(doc):
	with updating():
		doc.save(ignore_permissions=True)


def audit(doc, action, reason, before, after):
	if not reason or not reason.strip():
		frappe.throw(_("A reason is required."))
	from c4sky.report_visits import _creating_log

	token = _creating_log.set(True)
	try:
		frappe.get_doc(
			{
				"doctype": "Installation Visit Correction",
				"installation_report": doc.name,
				"installation_note": doc.installation_note,
				"action": action,
				"reason": reason.strip(),
				"changed_by": frappe.session.user,
				"changed_at": now_datetime(),
				"before_values": json.dumps(before, default=str, ensure_ascii=False),
				"after_values": json.dumps(after, default=str, ensure_ascii=False),
			}
		).insert(ignore_permissions=True)
	finally:
		_creating_log.reset(token)


def assign(doc, user):
	from frappe.desk.form.assign_to import add

	add(
		{
			"doctype": REPORT,
			"name": doc.name,
			"assign_to": [user],
			"description": _("Installation visit: {0}").format(doc.installation_note),
		}
	)


def close_assignment(doc, user):
	# Close only this app's report assignment, retaining its history.
	for name in frappe.get_all(
		"ToDo",
		filters={
			"reference_type": REPORT,
			"reference_name": doc.name,
			"allocated_to": user,
			"status": "Open",
		},
		pluck="name",
	):
		todo = frappe.get_doc("ToDo", name)
		todo.status = "Closed"
		todo.save(ignore_permissions=True)


@frappe.whitelist(methods=["POST"])
def order_report(report_name):
	require_manager()
	doc = locked_report(report_name)
	if doc.get("ordered_at"):
		return doc.name
	if not doc.get("installation_team"):
		frappe.throw(_("Select at least one technician before ordering."))
	users = set()
	for row in doc.installation_team:
		row.update(employee_details(row.employee, doc.get("company")))
		if row.visit_user in users:
			frappe.throw(_("Each technician must have a separate user account."))
		users.add(row.visit_user)
		row.visit_assigned = 1
		row.visit_status = "Ordered"
	doc.ordered_at = now_datetime()
	doc.status = "Ordered"
	save_report(doc)
	for row in doc.installation_team:
		assign(doc, row.visit_user)
	return doc.name


def current_technician(doc):
	if not doc.get("ordered_at"):
		frappe.throw(_("The Installation Manager must order this report first."))
	for row in doc.get("installation_team") or []:
		if row.get("visit_assigned") and row.get("visit_user") == frappe.session.user:
			details = employee_details(row.employee, doc.get("company"))
			if details["visit_user"] == frappe.session.user:
				return row
	frappe.throw(_("This report is not assigned to you."), frappe.PermissionError)


def capture_visit(doc, event, location):
	"""Caller holds the report lock. Original logs and effective summaries commit together."""
	from c4sky.report_visits import LOG_FIELDS, _creating_log

	row = current_technician(doc)
	field = dict(zip(("departure", "arrival", "completion"), TIMES, strict=True))[event]
	# Corrected/missing GPS events must not be recreated or overwrite a manager correction.
	if row.get(field):
		return {"event": event, "recorded_at": row.get(field), "employee": row.employee}
	index = TIMES.index(field)
	if row.visit_status != STATUSES[index]:
		frappe.throw(_("Record departure, site start and site finish in order."))
	stamp = now_datetime()
	row.set(field, stamp)
	row.visit_status = STATUSES[index + 1]
	validate_row(row)
	identity = json.dumps([REPORT, doc.name, row.employee, event], ensure_ascii=False)
	# A manually cleared timestamp may be recaptured, but its original GPS capture is immutable.
	existing = frappe.db.get_value(
		"Report Visit Log", {"event_key": hashlib.sha256(identity.encode()).hexdigest()}, "name"
	)
	if existing:
		frappe.throw(
			_("This event already has a GPS capture. Ask an Installation Manager to correct its time.")
		)
	log = frappe.get_doc(
		{
			"doctype": "Report Visit Log",
			"report_type": REPORT,
			"report": doc.name,
			"installation_note": doc.installation_note,
			"event": event,
			"recorded_at": stamp,
			"captured_by": frappe.session.user,
			"employee": row.employee,
			"event_key": hashlib.sha256(identity.encode()).hexdigest(),
			**location,
		}
	)
	token = _creating_log.set(True)
	try:
		log.insert(ignore_permissions=True)
	finally:
		_creating_log.reset(token)
	save_report(doc)
	if event == "completion":
		close_assignment(doc, row.visit_user)
	return {field: log.get(field) for field in LOG_FIELDS}


@frappe.whitelist(methods=["POST"])
def correct_technician(
	report_name, employee, status, departure_at=None, site_start=None, site_finish=None, reason=None
):
	require_manager()
	doc = locked_report(report_name)
	if not doc.get("ordered_at"):
		frappe.throw(_("Order the report before correcting a visit."))
	row = next((row for row in doc.installation_team if row.employee == employee), None)
	if not row:
		frappe.throw(_("Technician not found in this report."))
	before = {field: row.get(field) for field in ("employee", *ROW_FIELDS)}
	row.update(
		{
			"visit_status": status,
			"departure_at": departure_at or None,
			"site_start": site_start or None,
			"site_finish": site_finish or None,
			"manually_corrected": 1,
		}
	)
	validate_row(row)
	audit(doc, "Correct Visit", reason, before, {field: row.get(field) for field in before})
	save_report(doc)
	if row.get("visit_assigned"):
		if status == "Finished":
			close_assignment(doc, row.visit_user)
		else:
			assign(doc, row.visit_user)
	return doc.name


@frappe.whitelist(methods=["POST"])
def set_report_status(report_name, status=None, reason=None):
	require_manager()
	doc = locked_report(report_name)
	if not doc.get("ordered_at") or (status and status not in STATUSES):
		frappe.throw(_("Select a valid status for an ordered report."))
	before = {"status": doc.status, "status_override": doc.get("status_override")}
	doc.status_override = int(bool(status))
	doc.status = status or automatic_status(doc.installation_team)
	audit(
		doc, "Report Status", reason, before, {"status": doc.status, "status_override": doc.status_override}
	)
	save_report(doc)
	return doc.name


@frappe.whitelist(methods=["POST"])
def manage_technicians(report_name, employees, reason):
	require_manager()
	doc = locked_report(report_name)
	if not doc.get("ordered_at"):
		frappe.throw(_("Edit the draft team directly before ordering."))
	employees = frappe.parse_json(employees) if isinstance(employees, str) else employees
	if (
		not isinstance(employees, list)
		or not employees
		or not all(isinstance(e, str) for e in employees)
		or len(set(employees)) != len(employees)
	):
		frappe.throw(_("Select at least one technician, without duplicates."))
	before = [row.employee for row in doc.installation_team if row.get("visit_assigned")]
	users = set()
	for employee in employees:
		details = employee_details(employee, doc.get("company"))
		if details["visit_user"] in users:
			frappe.throw(_("Each technician must have a separate user account."))
		users.add(details["visit_user"])
		row = next((row for row in doc.installation_team if row.employee == employee), None)
		if row is None:
			row = doc.append("installation_team", details)
			row.visit_status = "Ordered"
		elif row.get("visit_user") and row.get("visit_user") != details["visit_user"]:
			frappe.throw(
				_(
					"The employee user has changed. Restore the original user mapping to retain visit identity."
				)
			)
		row.update(details)
		row.visit_assigned = 1
	for row in doc.installation_team:
		if row.employee not in employees:
			row.visit_assigned = 0
			close_assignment(doc, row.visit_user)
	audit(doc, "Change Team", reason, before, employees)
	save_report(doc)
	for row in doc.installation_team:
		if row.get("visit_assigned") and row.visit_status != "Finished":
			assign(doc, row.visit_user)
	return doc.name


def note_totals(name):
	# A locking read sees commits made while we waited for the note lock, even under
	# MariaDB repeatable-read. Sum those current rows, not an earlier transaction snapshot.
	rows = frappe.db.sql(
		"""select t.employee, t.working_hours, t.travel_time, t.total_time
		from `tabPayroll Employee Detail` t inner join `tabInstallation Report` r on r.name=t.parent
		where t.parenttype='Installation Report' and t.parentfield='installation_team'
		and r.installation_note=%s and r.docstatus != 2 and r.ordered_at is not null
		for update""",
		(name,),
		as_dict=True,
	)
	totals = {}
	for row in rows:
		values = totals.setdefault(row.employee, {"employee": row.employee, **dict.fromkeys(DURATIONS, 0)})
		for field in DURATIONS:
			values[field] += row.get(field) or 0
	return list(totals.values())


def sync_note_totals(doc, method=None):
	if not doc.get("installation_note"):
		return
	# Serialize different reports updating the same Installation Note before aggregating.
	frappe.db.sql(
		"select name from `tabInstallation Note` where name=%s for update", (doc.installation_note,)
	)
	note = frappe.get_doc("Installation Note", doc.installation_note, for_update=True)
	totals = {row["employee"]: row for row in note_totals(note.name)}
	seen = set()
	for row in note.get("installation_team_table") or []:
		values = totals.get(row.employee, {}) if row.employee not in seen else {}
		frappe.db.set_value(
			TEAM, row.name, {field: values.get(field) or 0 for field in DURATIONS}, update_modified=False
		)
		seen.add(row.employee)
	for employee, values in totals.items():
		if employee in seen:
			continue
		row = note.append(
			"installation_team_table",
			{
				"employee": employee,
				"employee_name": frappe.db.get_value("Employee", employee, "employee_name"),
				**{field: values.get(field) or 0 for field in DURATIONS},
			},
		)
		row.db_insert()
	frappe.db.set_value("Installation Note", note.name, "modified", now_datetime(), update_modified=False)
	if method == "on_cancel":
		for row in doc.get("installation_team") or []:
			if row.get("visit_user"):
				close_assignment(doc, row.visit_user)


def validate_note_totals(doc, method=None):
	if doc.is_new():
		for row in doc.get("installation_team_table") or []:
			row.update(dict.fromkeys(DURATIONS, 0))
		return
	frappe.db.sql("select name from `tabInstallation Note` where name=%s for update", (doc.name,))
	totals = {row["employee"]: row for row in note_totals(doc.name)}
	seen = set()
	for row in doc.get("installation_team_table") or []:
		values = totals.get(row.employee, {}) if row.employee not in seen else {}
		row.update({field: values.get(field) or 0 for field in DURATIONS})
		seen.add(row.employee)
	if set(totals) - seen:
		frappe.throw(_("Employees with report visits must remain in the Installation Team Table."))


def report_permission(doc, user=None, ptype=None):
	user = user or frappe.session.user
	if is_manager(user):
		return True
	if "Installation User" in frappe.get_roles(user):
		if ptype not in (None, "read", "write", "select", "print", "email", "report", "export"):
			return False
		return bool(
			doc.get("ordered_at")
			and any(
				row.get("visit_assigned") and row.get("visit_user") == user
				for row in doc.get("installation_team") or []
			)
		)
	return None


def report_query(user=None):
	user = user or frappe.session.user
	if is_manager(user) or "Installation User" not in frappe.get_roles(user):
		return ""
	return f"""exists (select 1 from `tabPayroll Employee Detail` t
		where t.parent=`tabInstallation Report`.name and t.parenttype='Installation Report'
		and t.parentfield='installation_team' and t.visit_assigned=1 and t.visit_user={frappe.db.escape(user)})"""


def technician_rows(filters=None):
	filters = filters or {}
	if not ({"Installation Manager", "Installation User"} & set(frappe.get_roles())):
		frappe.throw(_("Installation access is required."), frappe.PermissionError)
	conditions = [
		"r.docstatus != 2",
		"r.ordered_at is not null",
		"t.parenttype='Installation Report'",
		"t.parentfield='installation_team'",
	]
	values = {}
	if not is_manager():
		conditions.append("t.visit_user=%(user)s")
		values["user"] = frappe.session.user
	for key, column in (
		("employee", "t.employee"),
		("installation_note", "r.installation_note"),
		("installation_report", "r.name"),
		("status", "t.visit_status"),
	):
		if filters.get(key):
			conditions.append(f"{column}=%({key})s")
			values[key] = filters[key]
	# Date range uses site start when present, then departure, then scheduled visit date.
	if (
		filters.get("from_date")
		and filters.get("to_date")
		and get_datetime(filters["from_date"]) > get_datetime(filters["to_date"])
	):
		frappe.throw(_("From Date must be before To Date."))
	for key, operator in (("from_date", ">="), ("to_date", "<=")):
		if filters.get(key):
			conditions.append(f"date(coalesce(t.site_start,t.departure_at,r.inst_date)) {operator} %({key})s")
			values[key] = filters[key]
	rows = frappe.db.sql(
		"""select t.employee, t.employee_name, r.installation_note,
		r.name installation_report, date(coalesce(t.site_start,t.departure_at,r.inst_date)) inst_date,
		t.visit_status, t.visit_assigned, t.departure_at, t.site_start, t.site_finish,
		t.working_hours, t.travel_time, t.total_time, t.manually_corrected
		from `tabPayroll Employee Detail` t inner join `tabInstallation Report` r on r.name=t.parent
		where """
		+ " and ".join(conditions)
		+ " order by inst_date, r.name, t.idx",
		values,
		as_dict=True,
	)
	for row in rows:
		row.update(durations(row))
		row["incomplete"] = int(not row.get("site_finish"))
	return rows


@frappe.whitelist()
def get_note_visits(installation_note):
	note = frappe.get_doc("Installation Note", installation_note)
	note.check_permission("read")
	rows = technician_rows({"installation_note": installation_note})
	logs = []
	for name in dict.fromkeys(row.installation_report for row in rows):
		filters = {"report_type": REPORT, "report": name}
		if not is_manager():
			filters["captured_by"] = frappe.session.user
		logs.extend(
			frappe.get_all(
				"Report Visit Log",
				filters=filters,
				fields=["report", "employee", "event", "recorded_at", "latitude", "longitude", "accuracy"],
				order_by="recorded_at asc",
			)
		)
	return {"rows": rows, "logs": logs}
