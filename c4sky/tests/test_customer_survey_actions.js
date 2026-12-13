// Installation Note survey actions enforce role, state and escaped result rendering.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

function environment({ manager = true, docstatus = 1 } = {}) {
	const buttons = new Map();
	const calls = [];
	const messages = [];
	const dialogs = [];
	const frm = {
		doc: { name: "NOTE-1", docstatus }, is_new: () => false, is_dirty: () => false,
		remove_custom_button(label) { buttons.delete(label); },
		add_custom_button(label, callback) { buttons.set(label, callback); },
	};
	const context = {
		__: (value) => value,
		frappe: {
			user: { has_role: (role) => manager && role === "Installation Manager" },
			utils: { escape_html: (value) => String(value).replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll(">", "&gt;") },
			ui: {
				form: { on() {} },
				Dialog: class { constructor(options) { dialogs.push(options); } show() {} },
			},
			msgprint: (message) => messages.push(message),
			async call(options) {
				calls.push(options);
				return { message: options.method.endsWith("create_invitation") ? {
					status: "open", url: "https://erp.example/customer-feedback#token=secret", expires_at: "2026-12-27 12:00:00",
				} : { name: "CSR-1", date: "2026-12-13", ratings: [{ label: "Overall", value: 4 }],
					answers: { comments: "<script>bad</script>" } } };
			},
		},
	};
	vm.createContext(context);
	vm.runInContext(fs.readFileSync(path.join(__dirname, "../public/js/installation_note.js"), "utf8"), context);
	context.refresh_customer_survey_actions(frm);
	return { frm, buttons, calls, messages, dialogs, context };
}

async function main() {
	const manager = environment();
	assert.ok(manager.buttons.has("Create Survey Link"));
	assert.ok(manager.buttons.has("View Customer Feedback"));
	await manager.buttons.get("Create Survey Link")();
	assert.equal(manager.calls[0].type, "POST");
	assert.equal(manager.calls[0].args.installation_note, "NOTE-1");
	assert.ok(manager.dialogs[0].fields[0].default.includes("#token="));
	manager.frm.is_dirty = () => true;
	await manager.buttons.get("Create Survey Link")();
	assert.equal(manager.calls.length, 1);
	assert.match(manager.messages[0], /Save/);
	await manager.buttons.get("View Customer Feedback")();
	const rendered = manager.messages.at(-1).message;
	assert.ok(rendered.includes("&lt;script&gt;bad&lt;/script&gt;"));
	assert.ok(!rendered.includes("<script>"));
	assert.ok(rendered.includes("4 / 5"));

	assert.equal(environment({ manager: false }).buttons.size, 0);
	for (const docstatus of [0, 2]) {
		assert.equal(environment({ docstatus }).buttons.has("Create Survey Link"), false);
	}
	const completed = environment();
	completed.context.frappe.call = async () => ({ message: { status: "completed" } });
	await completed.buttons.get("Create Survey Link")();
	assert.equal(completed.dialogs.length, 0);
	assert.match(completed.messages[0], /already/);
	const missing = environment();
	missing.context.frappe.call = async () => ({ message: null });
	await missing.buttons.get("View Customer Feedback")();
	assert.match(missing.messages[0], /No customer feedback/);
	console.log("Installation Note survey action checks passed.");
}

main().catch((error) => { console.error(error); process.exitCode = 1; });
