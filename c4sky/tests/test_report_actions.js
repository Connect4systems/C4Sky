// Run with Node; uses a small Frappe form stub, without a site or browser.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const rowsByName = new Map();

function environment(filename) {
	const handlers = {};
	const calls = [];
	const messages = [];
	const mapped = [];
	const context = {
		__: (value) => value,
		frappe: {
			ui: { form: { on: (doctype, events) => { handlers[doctype] = events; } } },
			after_ajax: (callback) => callback(),
			model: {
				can_create: () => true,
				open_mapped_doc: (options) => mapped.push(options),
				set_value: async (doctype, name, values) => Object.assign(rowsByName.get(name), values),
			},
			call: async ({ args }) => ({ message: {
				item_code: { "صيانة": "Maint1", "تركيبات": "S1" }[args.order_type],
				item_name: "Service", description: "Service description",
			} }),
			new_doc: (...args) => calls.push(args),
			msgprint: (message) => messages.push(message),
		},
	};
	vm.runInNewContext(fs.readFileSync(path.join(__dirname, "../public/js", filename), "utf8"), context);
	return { handlers, calls, messages, mapped, context };
}

function form(order_type, overrides = {}) {
	const buttons = new Map();
	const frm = {
		doc: { name: "INS-001", order_type, custom_insptype: "بوابات", docstatus: 0, ...overrides },
		new_record: false,
		dirty: false,
		is_new() { return this.new_record; },
		is_dirty() { return this.dirty; },
		toggle_reqd(field, required) { this.items_required = required; },
		refresh_field() {},
		add_child(field, values) {
			const row = { doctype: "Installation Note Item", name: `row-${rowsByName.size}`, ...values };
			(this.doc[field] ||= []).push(row);
			rowsByName.set(row.name, row);
			return row;
		},
		toggle_display(field, show) { this.visible = show; },
		remove_custom_button(label) { buttons.delete(label); },
		add_custom_button(label, callback) { buttons.set(label, callback); },
		async set_value(key, value) {
			if (typeof key === "object") Object.assign(this.doc, key);
			else this.doc[key] = value;
		},
	};
	return { frm, buttons };
}

async function main() {
	const legacy = JSON.parse(fs.readFileSync(path.join(__dirname, "../fixtures/08_client_script.json"), "utf8"));
	for (const script of legacy) new vm.Script(script.script, { filename: script.name });
	for (const script of legacy.filter((script) => script.dt === "Installation Note")) {
		const validators = [];
		const { frm: emptyInspection } = form("معاينة");
		vm.runInNewContext(script.script, {
			frappe: { ui: { form: { on(doctype, events, callback) {
				if (doctype !== "Installation Note") return;
				if (events === "validate") validators.push(callback);
				else if (events.validate) validators.push(events.validate);
			} } } },
			$: { each: (rows, callback) => rows.forEach((row, index) => callback(index, row)) },
			locals: { "Installation Note": { "INS-001": emptyInspection.doc } },
			refresh_field() {},
		});
		for (const validate of validators) validate(emptyInspection, "Installation Note", "INS-001");
		assert.equal(emptyInspection.doc.total_qty, 0);
		assert.equal(emptyInspection.doc.total_amount, 0);
	}
	const env = environment("installation_note.js");
	const events = env.handlers["Installation Note"];
	for (const [order, expected] of [
		["معاينة", "Inspection Report"], ["تركيبات", "Installation Report"],
		["صيانة", "Installation Report"], ["", null], ["unknown", null],
	]) {
		const { frm, buttons } = form(order);
		buttons.set("Installation Report", () => {});
		events.refresh(frm);
		assert.deepEqual([...buttons.keys()], expected ? [expected] : []);
		assert.equal(frm.visible, order === "معاينة");
		if (expected) {
			buttons.get(expected)();
			if (order === "معاينة") {
				assert.equal(env.mapped.at(-1).method, "c4sky.inspection.make_inspection_report");
				assert.equal(env.mapped.at(-1).frm.doc.name, "INS-001");
			} else {
				assert.equal(env.calls.at(-1)[0], expected);
				assert.equal(env.calls.at(-1)[1].installation_note, "INS-001");
			}
		}
		assert.equal(frm.items_required, order !== "معاينة");
	}
	const { frm, buttons } = form("معاينة");
	events.refresh(frm);
	frm.doc.order_type = "صيانة";
	await events.order_type(frm);
	assert.deepEqual([...buttons.keys()], ["Installation Report"]);
	frm.dirty = true;
	const before = env.calls.length;
	buttons.get("Installation Report")();
	assert.equal(env.calls.length, before);
	frm.dirty = false;
	frm.doc.order_type = "معاينة";
	frm.doc.custom_insptype = "";
	events.custom_insptype(frm);
	buttons.get("Inspection Report")();
	assert.equal(env.calls.length, before);
	frm.new_record = true;
	events.refresh(frm);
	assert.equal(buttons.size, 0);

	// Defaults switch with order type, without duplicates or replacing linked source rows.
	const { frm: note } = form("صيانة");
	await events.order_type(note);
	assert.equal(note.doc.items.length, 1);
	assert.equal(note.doc.items[0].item_code, "Maint1");
	assert.equal(note.doc.items[0].qty, 1);
	await events.order_type(note);
	assert.equal(note.doc.items.length, 1);
	note.doc.order_type = "تركيبات";
	await events.order_type(note);
	assert.equal(note.doc.items.length, 1);
	assert.equal(note.doc.items[0].item_code, "S1");
	note.doc.items[0].sales_order_item = "SO-ROW-1";
	note.doc.order_type = "صيانة";
	await events.order_type(note);
	assert.equal(note.doc.items.length, 2);
	assert.equal(note.doc.items[0].item_code, "S1");
	assert.equal(note.doc.items[1].item_code, "Maint1");
	const { frm: survey } = form("معاينة");
	await events.order_type(survey);
	assert.equal(survey.items_required, false);
	assert.equal(survey.doc.items, undefined);
	frm.new_record = false;
	frm.doc.docstatus = 2;
	events.refresh(frm);
	assert.equal(buttons.size, 0);
	frm.doc.docstatus = 0;
	env.context.frappe.model.can_create = () => false;
	events.refresh(frm);
	assert.equal(buttons.size, 0);

	const inspection = environment("inspection_report.js");
	const inspectionEvents = inspection.handlers["Inspection Report"];
	const { frm: report } = form("معاينة", { installation_note: "INS-001" });
	report.set_query = (field, query) => { report.query = query; };
	inspectionEvents.setup(report);
	assert.equal(report.query().filters.order_type, "معاينة");
	inspectionEvents.onload(report);
	inspection.context.frappe.call = async () => ({ message: { inspection_type: "شاتر", mobile: "01012345678",
		technicians: [{ employee: "EMP-1", employee_name: "Technician One" }] } });
	report.new_record = true;
	report.trigger = (event) => inspectionEvents[event](report);
	await inspectionEvents.onload(report);
	assert.equal(report.doc.inspection_type, "شاتر");
	assert.equal(report.doc.technicians[0].employee, "EMP-1");
	report.doc.technicians[0].signature = "saved-signature";
	await inspectionEvents.installation_note(report);
	assert.equal(report.doc.technicians[0].signature, "saved-signature");
	assert.equal(report.doc.inspection_type, "شاتر");
	assert.equal(report.doc.mobile, "01012345678");
	report.doc.installation_note = "INS-002";
	report.doc.shutter_items = [{ qty: 1 }];
	inspection.context.frappe.call = async () => ({ message: { inspection_type: "بوابات" } });
	await inspectionEvents.installation_note(report);
	assert.equal(report.doc.installation_note, "INS-001");
	assert.equal(report.doc.inspection_type, "شاتر");
	report.doc.installation_note = "";
	await inspectionEvents.installation_note(report);
	assert.equal(report.doc.mobile, "");
	assert.equal(report.doc.inspection_type, "");

	// Explicit ordering remains available even when a customized layout hides status.
	const orderButtons = new Map();
	const properties = {};
	let managerRole = true;
	let orderCall;
	inspection.context.frappe.user = { has_role: () => managerRole };
	inspection.context.frappe.call = async (options) => { orderCall = options; return { message: "INSP-1" }; };
	const controls = {
		doc: { name: "INSP-1", docstatus: 0, status: "Draft" },
		is_new: () => false, is_dirty: () => false,
		set_df_property: (field, property, value) => { properties[`${field}.${property}`] = value; },
		refresh_field() {},
		add_custom_button: (label, callback) => orderButtons.set(label, callback),
		page: {
			set_indicator(label) { controls.indicator = label; },
			set_primary_action(label) { controls.primary = label; },
		},
		async reload_doc() { this.doc.status = "Ordered"; },
	};
	inspectionEvents.refresh(controls);
	assert.equal(properties["status.hidden"], 0);
	assert.equal(controls.primary, "Save");
	await orderButtons.get("Order")();
	assert.equal(orderCall.method, "c4sky.inspection.order_inspection_report");
	assert.equal(orderCall.args.report_name, "INSP-1");
	inspectionEvents.refresh(controls);
	assert.equal(controls.indicator, "Ordered");
	managerRole = false;
	orderButtons.clear();
	controls.doc.status = "Draft";
	inspectionEvents.refresh(controls);
	assert.equal(properties["status.read_only"], true);
	assert.equal(orderButtons.has("Order"), false);

	const installation = environment("installation_report.js");
	const queries = {};
	report.set_query = (field, table, query) => { queries[field] = query || table; };
	installation.handlers["Installation Report"].setup(report);
	assert.equal(JSON.stringify(queries.installation_note().filters.order_type), JSON.stringify(["in", ["تركيبات", "صيانة"]]));
	assert.equal(queries.employee().query, "c4sky.installation_workflow.technician_query");
	console.log("Report action and inspection form checks passed.");
}

main().catch((error) => { console.error(error); process.exitCode = 1; });
