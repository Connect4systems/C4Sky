"""Employee visit hours, scoped to the authenticated technician or installation manager."""

import frappe
from frappe import _

from c4sky.installation_workflow import technician_rows


def execute(filters=None):
	columns = [
		{
			"fieldname": "employee",
			"label": _("Technician"),
			"fieldtype": "Link",
			"options": "Employee",
			"width": 150,
		},
		{"fieldname": "employee_name", "label": _("Employee Name"), "fieldtype": "Data", "width": 180},
		{
			"fieldname": "installation_note",
			"label": _("Installation Note"),
			"fieldtype": "Link",
			"options": "Installation Note",
			"width": 180,
		},
		{
			"fieldname": "report_type",
			"label": _("Report Type"),
			"fieldtype": "Data",
			"width": 150,
		},
		{
			"fieldname": "report",
			"label": _("Report"),
			"fieldtype": "Dynamic Link",
			"options": "report_type",
			"width": 180,
		},
		{"fieldname": "submitted", "label": _("Submitted"), "fieldtype": "Check", "width": 100},
		{"fieldname": "report_status", "label": _("Report Status"), "fieldtype": "Data", "width": 120},
		{"fieldname": "inst_date", "label": _("Visit Date"), "fieldtype": "Date", "width": 110},
		{"fieldname": "visit_status", "label": _("Technician Status"), "fieldtype": "Data", "width": 120},
		{"fieldname": "visit_assigned", "label": _("Currently Assigned"), "fieldtype": "Check", "width": 100},
		*[
			{"fieldname": name, "label": _(label), "fieldtype": "Datetime", "width": 170}
			for name, label in (
				("departure_at", "Company Departure"),
				("site_start", "Site Start"),
				("site_finish", "Site Finish"),
			)
		],
		*[
			{"fieldname": name, "label": _(label), "fieldtype": "Float", "precision": 4, "width": 140}
			for name, label in (
				("working_hours", "Working Hours"),
				("travel_time", "Travel Time (hours)"),
				("total_time", "Total Time (hours)"),
			)
		],
		{"fieldname": "incomplete", "label": _("Incomplete Visit"), "fieldtype": "Check", "width": 110},
		{"fieldname": "reward", "label": _("Reward"), "fieldtype": "Currency", "width": 120},
		{
			"fieldname": "manually_corrected",
			"label": _("Manually Corrected"),
			"fieldtype": "Check",
			"width": 120,
		},
	]
	return columns, technician_rows(filters)
