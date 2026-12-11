// Run with Node. Simulates report forms and browser geolocation without a Frappe site.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

function setup(doctype = "Inspection Report") {
	const handlers = {};
	const buttons = new Map();
	const calls = [];
	const messages = [];
	const state = { logs: [], gps_calls: 0, mode: "success", next: "departure" };
	const wrapper = { html(value) { this.content = value; } };
	const stages = ["departure", "arrival", "completion"];
	const registrations = {};
	const frm = {
		doctype, doc: { name: "REPORT-001", docstatus: 0, status: "Draft" },
		perm: [{ write: 1 }], fields_dict: { visit_tracking: { $wrapper: wrapper } },
		new_record: false, dirty: false,
		is_new() { return this.new_record; },
		is_dirty() { return this.dirty; },
		async reload_doc() { await handlers[doctype].refresh(this); },
		remove_custom_button(label) { buttons.delete(label); },
		add_custom_button(label, callback) {
			const button = { callback, prop(key, value) { this[key] = value; } };
			buttons.set(label, button);
			return button;
		},
	};
	const context = {
		c4sky: { report_visits: {}, report_workflow: {} },
		__: (value) => value,
		navigator: { geolocation: { getCurrentPosition(success, failure, options) {
			state.gps_calls += 1;
			state.gps_options = options;
			if (state.mode === "denied") failure({ code: 1 });
			else if (state.mode === "deferred") state.resolve_gps = success;
			else success({ coords: { latitude: 30.0444, longitude: 31.2357, accuracy: 8.5 } });
		} } },
		frappe: {
			provide() {}, session: { user: "technician@example.com" },
			utils: { escape_html: (value) => value.replaceAll("&", "&amp;").replaceAll("<", "&lt;")
				.replaceAll(">", "&gt;").replaceAll('"', "&quot;").replaceAll("'", "&#39;") },
			datetime: { str_to_user: (value) => value },
			ui: { form: { on: (name, events) => {
				handlers[name] = { ...handlers[name], ...events };
				if (events.refresh) registrations[name] = (registrations[name] || 0) + 1;
			} } },
			msgprint: (message) => messages.push(message),
			async call({ method, args }) {
				calls.push({ method, args });
				if (method.endsWith("get_report_visits")) {
					if (state.load_error) throw new Error("Load failed");
					return { message: { logs: state.logs, next_event: state.next } };
				}
				assert.equal(method, "c4sky.report_visits.capture_report_visit");
				if (state.capture_error) throw new Error("Capture failed");
				state.logs.push({ ...args, name: `LOG-${state.logs.length + 1}`,
					captured_by: "technician@example.com", employee: "EMP-001",
					recorded_at: `2026-12-11 ${17 + state.logs.length}:10:00` });
				state.next = stages[stages.indexOf(args.event) + 1] || null;
				return { message: state.logs.at(-1) };
			},
		},
	};
	vm.createContext(context);
	vm.runInContext(fs.readFileSync(path.join(__dirname, "../public/js/report_visits.js"), "utf8"), context);
	return { frm, buttons, wrapper, calls, messages, state, context, registrations,
		refresh: () => handlers[doctype].refresh(frm) };
}

async function main() {
	const packaged = setup();
	const fixtures = JSON.parse(fs.readFileSync(path.join(__dirname, "../fixtures/08_client_script.json"), "utf8"));
	for (const script of fixtures.filter((script) => script.dt.endsWith(" Report"))) {
		vm.runInContext(script.script, packaged.context);
	}
	assert.equal(packaged.registrations["Inspection Report"], 2);
	assert.equal(packaged.registrations["Installation Report"], 2);
	for (const doctype of ["Inspection Report", "Installation Report"]) {
		const env = setup(doctype);
		await env.refresh();
		assert.equal(env.buttons.size, 1);
		assert.equal((env.wrapper.content.match(/ readonly/g) || []).length, 3);
		for (const event of ["departure", "arrival", "completion"]) {
			const button = [...env.buttons.values()][0];
			await button.callback();
			const capture = env.calls.findLast((call) => call.method.endsWith("capture_report_visit"));
			assert.equal(capture.args.event, event);
			assert.equal(capture.args.report_type, doctype);
			assert.equal(capture.args.report_name, "REPORT-001");
			assert.equal(capture.args.latitude, 30.0444);
			assert.equal(capture.args.accuracy, 8.5);
			assert.equal(capture.args.recorded_at, undefined);
			assert.equal(capture.args.captured_by, undefined);
			assert.equal(button.disabled, false);
		}
		assert.equal(env.buttons.size, 0);
		assert.equal(env.state.logs.length, 3);
		assert.equal(env.state.gps_calls, 3);
		assert.equal(env.state.gps_options.enableHighAccuracy, true);
		assert.equal(env.state.gps_options.maximumAge, 0);
		assert.equal(env.state.gps_options.timeout, 20000);
		assert.ok(env.wrapper.content.includes("google.com/maps?q="));
		assert.equal(env.frm.dirty, false);
	}

	const denied = setup();
	const noLayout = setup();
	delete noLayout.frm.fields_dict.visit_tracking;
	await noLayout.refresh();
	assert.equal(noLayout.buttons.size, 1);
	await denied.refresh();
	denied.state.mode = "denied";
	const retryButton = [...denied.buttons.values()][0];
	await retryButton.callback();
	assert.equal(denied.state.logs.length, 0);
	assert.equal(retryButton.disabled, false);
	assert.ok(denied.messages.at(-1).includes("اسمح"));
	denied.frm.dirty = true;
	denied.state.mode = "success";
	await retryButton.callback();
	assert.equal(denied.state.gps_calls, 1);
	denied.frm.dirty = false;
	await retryButton.callback();
	assert.equal(denied.state.logs.length, 1);

	// Assigned installation technicians can capture without general document write access.
	const assigned = setup("Installation Report");
	assigned.frm.perm[0].write = 0;
	await assigned.refresh();
	assert.equal(assigned.buttons.size, 1);
	assigned.state.next = null;
	await assigned.refresh();
	assert.equal(assigned.buttons.size, 0);

	const double = setup();
	await double.refresh();
	double.state.mode = "deferred";
	const once = [...double.buttons.values()][0];
	const pending = once.callback();
	await once.callback();
	assert.equal(double.state.gps_calls, 1);
	double.state.resolve_gps({ coords: { latitude: 30, longitude: 31, accuracy: 5 } });
	await pending;
	assert.equal(double.state.logs.length, 1);

	const stale = setup();
	await stale.refresh();
	stale.state.mode = "deferred";
	const navigation = [...stale.buttons.values()][0].callback();
	stale.frm.doc.name = "REPORT-002";
	stale.state.resolve_gps({ coords: { latitude: 30, longitude: 31, accuracy: 5 } });
	await navigation;
	assert.equal(stale.state.logs.length, 0);

	for (const mode of ["new", "readonly", "cancelled", "load_error"]) {
		const env = setup();
		if (mode === "new") env.frm.new_record = true;
		if (mode === "readonly") env.frm.perm[0].write = 0;
		if (mode === "cancelled") env.frm.doc.docstatus = 2;
		if (mode === "load_error") env.state.load_error = true;
		await env.refresh();
		assert.equal(env.buttons.size, 0);
		if (mode === "new") assert.equal(env.calls.length, 0);
	}

	const escaped = setup();
	escaped.state.logs = [{ event: "departure", captured_by: "other@example.com",
		employee: "<img src=x onerror=alert(1)>", recorded_at: "2026-12-11 17:10:00",
		latitude: 30, longitude: 31, accuracy: 5 }];
	await escaped.refresh();
	assert.ok(!escaped.wrapper.content.includes("<img"));
	assert.ok(escaped.wrapper.content.includes("&lt;img"));
	assert.equal(escaped.buttons.size, 1);
	console.log("Report visit form, GPS failure, permissions, and duplicate-click checks passed.");
}

main().catch((error) => { console.error(error); process.exitCode = 1; });
