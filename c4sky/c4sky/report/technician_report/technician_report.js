frappe.query_reports["Technician Report"] = {
	filters: [
		{ fieldname: "employee", label: __("Technician"), fieldtype: "Link", options: "Employee",
			get_query: () => ({ query: "c4sky.installation_workflow.technician_query" }) },
		{ fieldname: "from_date", label: __("From Date"), fieldtype: "Date" },
		{ fieldname: "to_date", label: __("To Date"), fieldtype: "Date" },
		{ fieldname: "installation_note", label: __("Installation Note"), fieldtype: "Link", options: "Installation Note" },
		{ fieldname: "installation_report", label: __("Installation Report"), fieldtype: "Link", options: "Installation Report" },
		{ fieldname: "status", label: __("Technician Status"), fieldtype: "Select", options: "\nOrdered\nOn Way\nIn Progress\nFinished" },
	],
};
