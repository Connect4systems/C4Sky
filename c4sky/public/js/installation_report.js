frappe.ui.form.on("Installation Report", {
	setup(frm) {
		frm.set_query("installation_note", () => ({
			filters: { order_type: ["in", ["تركيبات", "صيانة"]], docstatus: ["!=", 2] },
		}));
		frm.set_query("employee", "installation_team", () => ({
			query: "c4sky.installation_workflow.technician_query",
			filters: { company: frm.doc.company },
		}));
	},
	onload(frm) {
		if (frm.is_new() && !(frm.doc.installation_team || []).length) return frm.trigger("installation_note");
	},
	async installation_note(frm) {
		if (!frm.doc.installation_note || frm.doc.ordered_at || !frappe.user.has_role("Installation Manager")) return;
		const note = frm.doc.installation_note;
		const generation = (frm._installation_team_fetch || 0) + 1;
		frm._installation_team_fetch = generation;
		const { message } = await frappe.call({
			method: "c4sky.installation_workflow.get_note_team", args: { installation_note: note },
		});
		if (frm.doc.installation_note !== note || frm.doc.ordered_at || generation !== frm._installation_team_fetch) return;
		frm.clear_table("installation_team");
		for (const row of message || []) frm.add_child("installation_team", row);
		frm.refresh_field("installation_team");
	},
});
