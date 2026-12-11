// Run with Node; uses a small Frappe form stub, without a site or browser.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

function environment(filename) {
	const handlers = {};
	const calls = [];
	const messages = [];
	const context = {
		__: (value) => value,
		frappe: {
			ui: { form: { on: (doctype, events) => { handlers[doctype] = events; } } },
			after_ajax: (callback) => callback(),
			model: { can_create: () => true },
			new_doc: (...args) => calls.push(args),
			msgprint: (message) => messages.push(message),
		},
	};
	vm.runInNewContext(fs.readFileSync(path.join(__dirname, "../public/js", filename), "utf8"), context);
	return { handlers, calls, messages, context };
}

function form(order_type, overrides = {}) {
	const buttons = new Map();
	const frm = {
		doc: { name: "INS-001", order_type, custom_insptype: "بوابات", docstatus: 0, ...overrides },
		new_record: false,
		dirty: false,
		is_new() { return this.new_record; },
		is_dirty() { return this.dirty; },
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
			assert.equal(env.calls.at(-1)[0], expected);
			assert.equal(env.calls.at(-1)[1].installation_note, "INS-001");
		}
	}
	const { frm, buttons } = form("معاينة");
	events.refresh(frm);
	frm.doc.order_type = "صيانة";
	events.order_type(frm);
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
	inspection.context.frappe.call = async () => ({ message: { inspection_type: "شاتر", mobile: "01012345678" } });
	report.new_record = true;
	report.trigger = (event) => inspectionEvents[event](report);
	await inspectionEvents.onload(report);
	assert.equal(report.doc.inspection_type, "شاتر");
	await inspectionEvents.installation_note(report);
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

	const installation = environment("installation_report.js");
	installation.handlers["Installation Report"].setup(report);
	assert.equal(JSON.stringify(report.query().filters.order_type), JSON.stringify(["in", ["تركيبات", "صيانة"]]));
	console.log("Report action and inspection form checks passed.");
}

main().catch((error) => { console.error(error); process.exitCode = 1; });
