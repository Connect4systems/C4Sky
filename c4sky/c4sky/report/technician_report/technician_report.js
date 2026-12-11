frappe.query_reports["Technician Report"] = {
	filters: [
		{ fieldname: "employee", label: __("Technician"), fieldtype: "Link", options: "Employee",
			get_query: () => ({ query: "c4sky.installation_workflow.technician_query" }) },
		{ fieldname: "from_date", label: __("From Date"), fieldtype: "Date" },
		{ fieldname: "to_date", label: __("To Date"), fieldtype: "Date" },
		{ fieldname: "installation_note", label: __("Installation Note"), fieldtype: "Link", options: "Installation Note" },
		{ fieldname: "report_type", label: __("Report Type"), fieldtype: "Select", options: "\nInspection Report\nInstallation Report",
			on_change() { frappe.query_report.set_filter_value("report", ""); } },
		{ fieldname: "report", label: __("Report"), fieldtype: "Dynamic Link", options: "report_type" },
		{ fieldname: "submitted", label: __("Submitted"), fieldtype: "Select", options: [{label: __("All"),value:""},{label: __("Yes"),value:"1"},{label: __("No"),value:"0"}] },
		{ fieldname: "status", label: __("Technician Status"), fieldtype: "Select", options: "\nOrdered\nOn Way\nIn Progress\nFinished" },
	],
};
