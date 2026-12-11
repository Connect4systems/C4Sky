frappe.ui.form.on("Installation Report", {
	setup(frm) {
		frm.set_query("installation_note", () => ({
			filters: { order_type: ["in", ["تركيبات", "صيانة"]], docstatus: ["!=", 2] },
		}));
	},
});
