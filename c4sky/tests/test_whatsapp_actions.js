// Settings actions queue explicit tests, protect secrets, and never send on refresh.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

async function main() {
	const handlers = {};
	const buttons = new Map();
	const dialogs = [];
	const calls = [];
	const routes = [];
	const messages = [];
	const context = {
		__: (value) => value,
		frappe: {
			user: { has_role: () => true }, utils: { escape_html: (value) => String(value).replaceAll("<", "&lt;") },
			ui: { form: { on(name, events) { handlers[name] = events; } },
				Dialog: class { constructor(options) { Object.assign(this, options); dialogs.push(this); } show() {} hide() {} },
			},
			msgprint: (value) => messages.push(value), set_route: (...args) => routes.push(args),
			async call(options) {
				calls.push(options);
				return { message: options.method.endsWith("get_webhook_url") ? "https://erp.example/webhook?key=private" : {message_log: "WA-1"} };
			},
		},
	};
	const frm = {doc: {test_mobile_number: "01119997599", name: "WA-1", status: "Failed"},
		is_dirty: () => false, add_custom_button(label, callback) { buttons.set(label, callback); }, async reload_doc() {}};
	vm.createContext(context);
	vm.runInContext(fs.readFileSync(path.join(__dirname, "../c4sky/doctype/whatsapp_settings/whatsapp_settings.js"), "utf8"), context);
	handlers["WhatsApp Settings"].refresh(frm);
	assert.equal(calls.length, 0);
	await buttons.get("Send Test Survey")();
	assert.equal(calls.length, 0, "Opening the test dialog must not send");
	await dialogs[0].primary_action({installation_note: "NOTE-1"});
	assert.equal(calls[0].method, "c4sky.whatsapp.messaging.send_test_survey");
	assert.equal(calls[0].args.installation_note, "NOTE-1");
	assert.equal(calls[0].args.recipient, undefined, "The server selects the test destination");
	assert.deepEqual(routes[0], ["Form", "WhatsApp Message Log", "WA-1"]);
	await buttons.get("Get Webhook URL")();
	assert.equal(dialogs[1].fields[0].default, "https://erp.example/webhook?key=private");
	frm.is_dirty = () => true;
	await buttons.get("Get Webhook URL")();
	assert.equal(calls.length, 2);
	assert.match(messages.at(-1), /Save/);
	vm.runInContext(fs.readFileSync(path.join(__dirname, "../c4sky/doctype/whatsapp_message_log/whatsapp_message_log.js"), "utf8"), context);
	buttons.clear();
	handlers["WhatsApp Message Log"].refresh(frm);
	await buttons.get("Retry Message")();
	assert.equal(calls.at(-1).args.message_name, "WA-1");
	buttons.clear(); frm.doc.status = "Provider Queued";
	handlers["WhatsApp Message Log"].refresh(frm);
	assert.equal(buttons.size, 0);
	frm.doc.provider_message_id = "provider-id-1";
	handlers["WhatsApp Message Log"].refresh(frm);
	await buttons.get("Refresh Delivery Status")();
	assert.equal(calls.at(-1).method, "c4sky.whatsapp.tracking.refresh_status");
	assert.equal(calls.at(-1).args.message_name, "WA-1");
	console.log("WhatsApp settings and retry action checks passed.");
}

main().catch((error) => { console.error(error); process.exitCode = 1; });
