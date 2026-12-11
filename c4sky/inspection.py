"""Report source validation and inspection details shared with the mobile forms."""

import frappe
from frappe import _

INSPECTION_TYPES = ("بوابات", "انظمة مراقبة", "شاتر", "اخري")
INSTALLATION_TYPES = ("تركيبات", "صيانة")
TABLE_TYPES = {
	"gate_items": "بوابات",
	"shutter_items": "شاتر",
	"camera_items": "انظمة مراقبة",
	"cable_items": "انظمة مراقبة",
	"accessory_items": "انظمة مراقبة",
	"general_items": "اخري",
}


def get_source(name, report_type):
	if not name:
		frappe.throw(_("Please select an Installation Note."))
	note = frappe.get_doc("Installation Note", name)
	note.check_permission("read")
	if note.docstatus == 2:
		frappe.throw(_("Cannot create a report for a cancelled Installation Note."))
	allowed = ("معاينة",) if report_type == "Inspection Report" else INSTALLATION_TYPES
	if note.get("order_type") not in allowed:
		frappe.throw(_("{0} requires Order Type: {1}.").format(report_type, ", ".join(allowed)))
	if report_type == "Inspection Report" and note.get("custom_insptype") not in INSPECTION_TYPES:
		frappe.throw(_("Please select an inspection type on the Installation Note first."))
	return note


@frappe.whitelist()
def get_inspection_details(installation_note):
	note = get_source(installation_note, "Inspection Report")
	return {**inspection_details(note), "technicians": inspection_technicians(note)}


@frappe.whitelist()
def make_inspection_report(source_name, target_doc=None):
	"""Return an unsaved report with the source link and details already populated."""
	note = get_source(source_name, "Inspection Report")
	report = frappe.new_doc("Inspection Report")
	report.check_permission("create")
	report.update(
		{
			"installation_note": note.name,
			**inspection_details(note),
			"technicians": inspection_technicians(note),
		}
	)
	return report


def inspection_technicians(note):
	seen = set()
	team = []
	for row in note.get("installation_team_table") or []:
		if row.get("employee") and row.employee not in seen:
			team.append({"employee": row.employee, "employee_name": row.get("employee_name")})
			seen.add(row.employee)
	return team


def inspection_details(note):
	return {
		"inspection_type": note.get("custom_insptype"),
		"customer": note.get("customer"),
		"customer_name": note.get("customer_name"),
		"mobile": frappe.db.get_value("Customer", note.customer, "رقم_الموبيل"),
		"customer_address": note.get("customer_address"),
		"address_display": note.get("address_display"),
		"company": note.get("company"),
	}


def validate_inspection_report(doc, method=None):
	note = get_source(doc.get("installation_note"), "Inspection Report")
	inspection_type = note.get("custom_insptype")
	previous = doc.get_doc_before_save()
	if previous and previous.get("installation_note") != doc.get("installation_note"):
		frappe.throw(_("Create a new report to use a different Installation Note."))
	if previous and previous.get("inspection_type") != inspection_type:
		frappe.throw(
			_("The inspection type has changed. Create a new report to preserve the existing inspection.")
		)
	for table, expected_type in TABLE_TYPES.items():
		if doc.get(table) and expected_type != inspection_type:
			frappe.throw(_("Remove rows from tables that do not match the inspection type before saving."))
	if inspection_type != "انظمة مراقبة" and any(
		doc.get(field) for field in ("recorder_type", "recorder_qty", "network_provider")
	):
		frappe.throw(_("Recording device and network details are only available for camera inspections."))
	doc.update(inspection_details(note))
	if not doc.get("technicians") and (not previous or previous.get("status") in (None, "Draft", "مسودة")):
		doc.update({"technicians": inspection_technicians(note)})
	for table in (*TABLE_TYPES, "technicians"):
		for row in doc.get(table) or []:
			for field in ("qty", "length", "width", "incentive"):
				if (row.get(field) or 0) < 0:
					frappe.throw(_("Quantities and dimensions cannot be negative."))
	if (doc.get("recorder_qty") or 0) < 0:
		frappe.throw(_("Quantities and dimensions cannot be negative."))


def validate_installation_report(doc, method=None):
	note = get_source(doc.get("installation_note"), "Installation Report")
	doc.company = note.get("company")


def validate_inspection_status(doc, method=None):
	"""Only Installation Managers control the inspection's operational status."""
	legacy = {"مسودة": "Draft", "قيد المعاينة": "In Progress", "مكتملة": "Finished"}
	previous = doc.get_doc_before_save()
	status = legacy.get(doc.get("status"), doc.get("status")) or "Draft"
	old_status = (legacy.get(previous.get("status"), previous.get("status")) if previous else None) or "Draft"
	if status not in ("Draft", "Ordered", "On Way", "In Progress", "Finished", "Submitted"):
		frappe.throw(_("Invalid inspection status."))
	if status != old_status and "Installation Manager" not in frappe.get_roles():
		frappe.throw(
			_("Only an Installation Manager can change the inspection status."), frappe.PermissionError
		)
	if status == "Submitted" and (not previous or previous.get("docstatus") != 1):
		frappe.throw(_("Use Submit after the inspection is Finished."))
	if old_status == "Draft" and status in ("On Way", "In Progress", "Finished"):
		frappe.throw(_("Set the inspection to Ordered and save before starting or finishing it."))
	doc.update({"status": status})


def submit_inspection_report(doc, method=None):
	if "Installation Manager" not in frappe.get_roles():
		frappe.throw(
			_("Only an Installation Manager can submit an Inspection Report."), frappe.PermissionError
		)
	if doc.get("status") != "Finished":
		frappe.throw(_("Finish the inspection before submitting the report."))
	doc.update({"status": "Submitted"})


@frappe.whitelist(methods=["POST"])
def order_inspection_report(report_name):
	if "Installation Manager" not in frappe.get_roles():
		frappe.throw(_("Only an Installation Manager can order an Inspection Report."), frappe.PermissionError)
	report = frappe.get_doc("Inspection Report", report_name, for_update=True)
	report.check_permission("write")
	if report.docstatus != 0:
		frappe.throw(_("Only an unsubmitted inspection can be ordered."))
	if report.get("status") in ("Ordered", "On Way", "In Progress"):
		return report.name
	if report.get("status") not in (None, "", "Draft", "مسودة"):
		frappe.throw(_("Only a Draft inspection can be ordered."))
	report.update({"status": "Ordered"})
	report.save()
	return report.name
