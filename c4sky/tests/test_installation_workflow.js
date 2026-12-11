// Installation Manager controls and the role-filtered employee search, without a live site.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

function environment(manager = true, doctype = "Installation Report") {
	const handlers = {};
	const buttons = new Map();
	const calls = [];
	const dialogs = [];
	const messages = [];
	const queries = {};
	const frm = {
		doctype,
		page: {set_indicator(label) {frm.indicator = label;}, set_primary_action(label) {frm.primary = label;}},
		doc: { name: "REP-1", installation_note: "NOTE-1", company: "Company", status: "Draft", docstatus: 0, installation_team: [] },
		is_new: () => false, is_dirty: () => false,
		set_query(field, table, query) { queries[field] = query || table; },
		set_df_property(field, property, value) { this[`${field}_${property}`] = value; },
		add_custom_button(label, callback) { buttons.set(label, callback); },
		clear_table(field) { this.doc[field] = []; },
		add_child(field, row) { this.doc[field].push(row); },
		refresh_field() {},
		async reload_doc() { this.reloaded = true; },
	};
	const context = {
		c4sky: { report_workflow: {} },
		__: (text) => text,
		frappe: {
			provide() {},
			user: { has_role: (role) => manager && role === "Installation Manager" },
			ui: { form: { on(doctype, events) { handlers[doctype] = { ...handlers[doctype], ...events }; } },
				Dialog: class {
					constructor(options) { Object.assign(this, options); this.values = {}; dialogs.push(this); this.fields.forEach((field) => field.onchange?.()); }
					show() {} hide() { this.hidden = true; }
					get_value(field) { return this.values[field]; }
					set_values(values) {
						for (const key of ["departure_at", "site_start", "site_finish"]) {
							if (values[key]) assert.ok(!/\.\d+$/.test(values[key]), "Native Frappe datetime validator rejects microseconds");
						}
						Object.assign(this.values, values);
					}
					set_value(field, value) {
						this.values[field] = value;
						this.fields.find((f) => f.fieldname === field)?.onchange?.();
					}
				},
			},
			msgprint: (message) => messages.push(message), set_route() {}, query_reports: {},
			async call(options) { calls.push(options); return { message: [{ employee: "EMP-1" }, { employee: "EMP-2" }] }; },
		},
	};
	vm.createContext(context);
	const specific = doctype === "Inspection Report" ? "inspection_report.js" : "installation_report.js";
	vm.runInContext(fs.readFileSync(path.join(__dirname, "../public/js", specific), "utf8"), context);
	vm.runInContext(fs.readFileSync(path.join(__dirname, "../public/js/report_workflow.js"), "utf8"), context);
	return { frm, handlers: handlers[doctype], buttons, calls, dialogs, messages, context, queries };
}

async function main() {
	const manager = environment();
	manager.handlers.setup(manager.frm);
	assert.equal(manager.queries.employee().query, "c4sky.installation_workflow.technician_query");
	await manager.handlers.installation_note(manager.frm);
	assert.equal(manager.frm.doc.installation_team.length, 2);
	manager.handlers.refresh(manager.frm);
	assert.equal(manager.frm.installation_team_read_only, false);
	assert.equal(manager.frm.status_hidden, 0);
	assert.equal(manager.frm.status_read_only, 1);
	assert.ok(manager.buttons.has("Order"));
	manager.frm.is_dirty = () => true;
	await manager.buttons.get("Order")();
	assert.equal(manager.calls.length, 1);
	assert.equal(manager.messages.length, 1);
	manager.frm.is_dirty = () => false;
	await manager.buttons.get("Order")();
	assert.equal(manager.calls.at(-1).method, "c4sky.installation_workflow.order_report");
	assert.equal(manager.calls.at(-1).args.report_name, "REP-1");
	assert.ok(manager.frm.reloaded);

	const ordered = environment();
	ordered.frm.doc.ordered_at = "2026-12-11 08:00:00";
	ordered.frm.doc.installation_team = [{ employee: "EMP-1", employee_name: "Technician", visit_assigned: 1, visit_status: "In Progress", departure_at: "2026-12-11 08:00:00.123456", site_start: "2026-12-11 09:00:00.953280" }];
	ordered.handlers.refresh(ordered.frm);
	assert.ok(!ordered.buttons.has("Order"));
	assert.equal(ordered.frm.installation_team_read_only, true);
	ordered.buttons.get("Correct Technician Visit")();
	const correction = ordered.dialogs.at(-1);
	assert.equal(correction.values.site_start, "2026-12-11 09:00:00");
	await correction.primary_action({ employee: "EMP-1", status: "Finished", reason: "Forgot to finish", departure_at: "2026-12-11 08:00:00.123456", site_start: "2026-12-11 09:00:00.953280", site_finish: "2026-12-11 13:30:00" });
	assert.equal(ordered.calls.at(-1).method, "c4sky.installation_workflow.correct_technician");
	assert.ok(correction.hidden);
	ordered.buttons.get("Manage Technicians")();
	const team = ordered.dialogs.at(-1);
	assert.equal(team.fields[0].fields[0].get_query().query, "c4sky.installation_workflow.technician_query");
	await team.primary_action({ team: [{ employee: "EMP-2" }], reason: "Replacement" });
	assert.equal(ordered.calls.at(-1).args.employees[0], "EMP-2");
	ordered.buttons.get("Set Report Status")();
	await ordered.dialogs.at(-1).primary_action({ status: "Automatic", reason: "Restore calculation" });
	assert.equal(ordered.calls.at(-1).args.status, null);
	assert.equal(ordered.calls.at(-1).args.report_type, "Installation Report");
	ordered.buttons.get("Review Rewards")();
	await ordered.dialogs.at(-1).primary_action({rewards: [{employee: "EMP-1", reward: 75}], reason: "Approved"});
	assert.equal(ordered.calls.at(-1).method, "c4sky.installation_workflow.review_rewards");

	const inspection = environment(true, "Inspection Report");
	inspection.frm.doc.ordered_at = "2026-12-11 08:00:00";
	inspection.frm.doc.status = "In Progress";
	inspection.frm.doc.technicians = [{employee: "EMP-1", visit_assigned: 1, visit_status: "In Progress",
		departure_at: "2026-12-11 08:00:00.123456", site_start: "2026-12-11 09:00:00.953280", incentive: 50}];
	inspection.handlers.refresh(inspection.frm);
	assert.equal(inspection.frm.indicator, "In Progress");
	assert.equal(inspection.context.frappe.listview_settings["Inspection Report"].has_indicator_for_draft, true);
	assert.equal(inspection.context.frappe.listview_settings["Installation Report"].get_indicator({status:"Ordered",docstatus:0})[0], "Ordered");
	assert.equal(inspection.frm.primary, "Save");
	inspection.buttons.get("Correct Technician Visit")();
	assert.equal(inspection.dialogs.at(-1).values.departure_at, "2026-12-11 08:00:00");
	assert.equal(inspection.dialogs.at(-1).values.site_start, "2026-12-11 09:00:00");
	await inspection.dialogs.at(-1).primary_action({employee: "EMP-1", status: "Finished", reason: "Review"});
	assert.equal(inspection.calls.at(-1).args.report_type, "Inspection Report");
	inspection.frm.doc.docstatus = 1;
	inspection.frm.doc.status = "Submitted";
	inspection.buttons.clear();
	inspection.handlers.refresh(inspection.frm);
	assert.equal(inspection.frm.indicator, "Submitted");
	assert.ok(!inspection.buttons.has("Correct Technician Visit"));
	assert.ok(!inspection.buttons.has("Review Rewards"));
	assert.equal(inspection.frm.technicians_read_only, true);

	const user = environment(false);
	user.handlers.refresh(user.frm);
	assert.ok(!user.buttons.has("Order"));
	assert.ok(!user.buttons.has("Manage Technicians"));
	assert.equal(user.frm.installation_team_read_only, true);
	await user.handlers.installation_note(user.frm);
	assert.equal(user.calls.length, 0);

	vm.runInContext(fs.readFileSync(path.join(__dirname, "../c4sky/report/technician_report/technician_report.js"), "utf8"), manager.context);
	const report = manager.context.frappe.query_reports["Technician Report"];
	assert.equal(report.filters.find((f) => f.fieldname === "employee").get_query().query, "c4sky.installation_workflow.technician_query");
	console.log("Installation Manager controls, corrections, assignments and Technician Report filters passed.");
}

main().catch((error) => { console.error(error); process.exitCode = 1; });
