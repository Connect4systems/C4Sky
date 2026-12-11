"""Report-scoped visit captures; System Managers may delete stored logs."""

import hashlib
import json
import math
from contextvars import ContextVar

import frappe
from frappe import _
from frappe.utils import now_datetime

REPORT_TYPES = ("Inspection Report", "Installation Report")
EVENTS = ("departure", "arrival", "completion")
LEGACY_TIMES = ("departure_time", "arrival_time", "completion_time")
LOG_FIELDS = (
	"name",
	"event",
	"recorded_at",
	"captured_by",
	"employee",
	"latitude",
	"longitude",
	"accuracy",
)
_creating_log = ContextVar("c4sky_creating_visit_log", default=False)


def protect_visit_log(doc, method=None, *args, **kwargs):
	if not _creating_log.get() or not doc.is_new():
		frappe.throw(
			_("Visit captures cannot be manually created, edited, renamed or deleted."),
			frappe.PermissionError,
		)


def allow_visit_log_delete(doc, method=None):
	"""Deletion is a System Manager operation, including ignore-permission callers."""
	if "System Manager" not in frappe.get_roles():
		frappe.throw(_("Only a System Manager can delete Report Visit Log records."), frappe.PermissionError)


def preserve_legacy_times(doc, method=None):
	"""Keep historical values unchanged; current visit times come exclusively from logs."""
	previous = doc.get_doc_before_save()
	for field in LEGACY_TIMES:
		doc.set(field, previous.get(field) if previous else None)


def get_report(report_type, report_name, write=False):
	if report_type not in REPORT_TYPES or not report_name:
		frappe.throw(_("Please select a saved Inspection Report or Installation Report."))
	if frappe.session.user == "Guest":
		frappe.throw(_("Please sign in to access report visits."), frappe.PermissionError)
	report = frappe.get_doc(report_type, report_name)
	report.check_permission("read")
	if write:
		report.check_permission("write")
		if report.docstatus == 2 or report.get("status") == "Cancelled":
			frappe.throw(_("Cannot record a visit for a cancelled report."))
	return report


def location_values(latitude, longitude, accuracy):
	values = []
	for value in (latitude, longitude, accuracy):
		try:
			if value is None or isinstance(value, bool):
				raise ValueError
			number = float(value)
			if not math.isfinite(number):
				raise ValueError
		except (TypeError, ValueError, OverflowError):
			frappe.throw(_("A valid current location and GPS accuracy are required. Please retry."))
		values.append(number)
	lat, lon, acc = values
	if not (-90 <= lat <= 90 and -180 <= lon <= 180 and acc >= 0):
		frappe.throw(_("The reported location or GPS accuracy is invalid. Please retry."))
	return {"latitude": lat, "longitude": lon, "accuracy": acc}


def next_event(events):
	recorded = {event.get("event") for event in events}
	return next((event for event in EVENTS if event not in recorded), None)


def inspection_visit_status(report, logs):
	"""Finish only after every listed technician has completed their own visit."""
	expected = {row.get("employee") for row in report.get("technicians") or [] if row.get("employee")}
	if expected:
		completed = {log.get("employee") for log in logs if log.get("event") == "completion"}
	else:
		expected = {log.get("captured_by") for log in logs}
		completed = {log.get("captured_by") for log in logs if log.get("event") == "completion"}
	if expected and expected <= completed:
		return "Finished"
	if any(log.get("event") in ("arrival", "completion") for log in logs):
		return "In Progress"
	if logs:
		return "On Way"
	return "Ordered"


@frappe.whitelist()
def get_report_visits(report_type, report_name):
	report = get_report(report_type, report_name)
	filters = {"report_type": report_type, "report": report_name}
	if report_type == "Installation Report":
		from c4sky.installation_workflow import current_technician, is_manager

		if not is_manager():
			filters["captured_by"] = frappe.session.user
	logs = frappe.get_all(
		"Report Visit Log",
		filters=filters,
		fields=list(LOG_FIELDS),
		order_by="recorded_at asc, creation asc",
	)
	current = [log for log in logs if log.get("captured_by") == frappe.session.user]
	if report_type == "Installation Report":
		row = next(
			(
				row
				for row in report.get("installation_team") or []
				if row.get("visit_assigned") and row.get("visit_user") == frappe.session.user
			),
			None,
		)
		next_capture = None
		if row and report.get("ordered_at"):
			current_technician(report)
			index = ("Ordered", "On Way", "In Progress", "Finished").index(row.visit_status)
			next_capture = EVENTS[index] if index < len(EVENTS) else None
		return {"logs": logs, "next_event": next_capture, "technician": row.as_dict() if row else None}
	can_capture = report.docstatus == 0 and report.get("status") in (
		"Ordered",
		"On Way",
		"In Progress",
		"قيد المعاينة",
	)
	return {"logs": logs, "next_event": next_event(current) if can_capture else None}


@frappe.whitelist(methods=["POST"])
def capture_report_visit(report_type, report_name, event, latitude, longitude, accuracy):
	if report_type == "Installation Report":
		from c4sky.installation_workflow import capture_visit, locked_report

		if event not in EVENTS:
			frappe.throw(_("Invalid visit event."))
		location = location_values(latitude, longitude, accuracy)
		return capture_visit(locked_report(report_name), event, location)
	report = get_report(report_type, report_name, write=True)
	if event not in EVENTS:
		frappe.throw(_("Invalid visit event."))
	location = location_values(latitude, longitude, accuracy)
	# The table name comes exclusively from REPORT_TYPES. Lock the report to serialize captures.
	locked = frappe.db.sql(
		f"select docstatus, status from `tab{report_type}` where name=%s for update",
		(report_name,),
		as_dict=True,
	)
	if not locked or locked[0].docstatus == 2 or locked[0].status == "Cancelled":
		frappe.throw(_("Cannot record a visit for a missing or cancelled report."))
	if locked[0].docstatus != 0 or locked[0].status in ("Submitted", "Draft", "مسودة", None, ""):
		frappe.throw(
			_(
				"An Installation Manager must set the inspection to Ordered before visits. Submitted reports cannot record visits."
			)
		)
	report = frappe.get_doc(report_type, report_name, for_update=True)
	# A locking read sees newly committed captures even with MySQL repeatable-read transactions.
	logs = frappe.db.sql(
		"""select name, event, recorded_at, captured_by, employee, latitude, longitude, accuracy
		from `tabReport Visit Log`
		where report_type=%s and report=%s and captured_by=%s for update""",
		(report_type, report_name, frappe.session.user),
		as_dict=True,
	)
	duplicate = next((log for log in logs if log.event == event), None)
	if duplicate:
		return duplicate
	if next_event(logs) != event:
		frappe.throw(_("Record departure, then arrival, then completion, in that order."))
	employee_filters = {"user_id": frappe.session.user, "status": "Active"}
	if report.get("company"):
		employee_filters["company"] = report.company
	employee = frappe.db.get_value("Employee", employee_filters, "name")
	team = {row.get("employee") for row in report.get("technicians") or [] if row.get("employee")}
	if team and employee not in team:
		frappe.throw(
			_("Only technicians listed in this inspection can record a visit."), frappe.PermissionError
		)
	identity = json.dumps([report_type, report_name, frappe.session.user, event], ensure_ascii=False)
	log = frappe.get_doc(
		{
			"doctype": "Report Visit Log",
			"report_type": report_type,
			"report": report_name,
			"event": event,
			"recorded_at": now_datetime(),
			"captured_by": frappe.session.user,
			"employee": employee,
			"installation_note": report.get("installation_note"),
			"event_key": hashlib.sha256(identity.encode()).hexdigest(),
			**location,
		}
	)
	token = _creating_log.set(True)
	try:
		log.insert(ignore_permissions=True)
	finally:
		_creating_log.reset(token)
	team_logs = frappe.db.sql(
		"""select employee, captured_by, event from `tabReport Visit Log`
		where report_type=%s and report=%s for update""",
		(report_type, report_name),
		as_dict=True,
	)
	report.db_set("status", inspection_visit_status(report, team_logs))
	return {field: log.get(field) for field in LOG_FIELDS}
