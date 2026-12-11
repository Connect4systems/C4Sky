"""Report-scoped visit captures; System Managers may delete stored logs."""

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
	from c4sky.installation_workflow import report_permission

	if not report_permission(report, ptype="read"):
		frappe.throw(_("This report is not assigned to you."), frappe.PermissionError)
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


@frappe.whitelist()
def get_report_visits(report_type, report_name):
	from c4sky.installation_workflow import is_manager, team_rows

	report = get_report(report_type, report_name)
	filters = {"report_type": report_type, "report": report_name}
	if not is_manager():
		filters["captured_by"] = frappe.session.user
	logs = frappe.get_all(
		"Report Visit Log", filters=filters, fields=list(LOG_FIELDS), order_by="recorded_at asc, creation asc"
	)
	row = next(
		(
			row
			for row in team_rows(report)
			if row.get("visit_assigned") and row.get("visit_user") == frappe.session.user
		),
		None,
	)
	next_capture = None
	if row and report.docstatus == 0 and report.get("ordered_at"):
		index = ("Ordered", "On Way", "In Progress", "Finished").index(row.visit_status)
		next_capture = EVENTS[index] if index < len(EVENTS) else None
	return {"logs": logs, "next_event": next_capture, "technician": row.as_dict() if row else None}


@frappe.whitelist(methods=["POST"])
def capture_report_visit(report_type, report_name, event, latitude, longitude, accuracy):
	from c4sky.installation_workflow import capture_visit, locked_report, report_config

	report_config(report_type)
	if event not in EVENTS:
		frappe.throw(_("Invalid visit event."))
	location = location_values(latitude, longitude, accuracy)
	return capture_visit(locked_report(report_name, report_type), event, location)
