// Customer page checks with a DOM stub; no live site or customer messages.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

class Element {
	constructor() { this.children = []; this.events = {}; this.hidden = false; this.textContent = ""; }
	appendChild(child) { this.children.push(child); }
	append(...children) { this.children.push(...children); }
	addEventListener(name, handler) { this.events[name] = handler; }
	reportValidity() { return true; }
}

async function environment({ token = "a".repeat(43), state = "open", failure = false } = {}) {
	const elements = Object.fromEntries([
		"survey-form", "survey-status", "survey-submit", "survey-reference", "survey-ratings", "survey-defects",
	].map((name) => [name, new Element()]));
	elements["survey-form"].hidden = true;
	const calls = [];
	let ready;
	const context = {
		__: (value) => value,
		window: { location: { hash: token ? `#token=${token}` : "" } },
		URLSearchParams,
		FormData: class {
			entries() { return Object.entries({ overall_performance: "4", defects: "Apparently, defect-free", select_1: "Yes" }); }
		},
		document: {
			getElementById: () => ({ querySelector: (selector) => elements[selector.slice(1)] }),
			createElement: () => new Element(),
		},
		frappe: {
			ready(callback) { ready = callback(); },
			async call(options) {
				calls.push(options);
				if (failure) throw new Error("Server error");
				return { message: options.method.endsWith("get_survey") ? {
					status: state, customer_name: "<script>customer</script>", installation_note: "NOTE-1",
					ratings: [{fieldname: "overall_performance", label: "Overall performance"}],
					defects: ["Apparently, defect-free"],
				} : { status: "completed" } };
			},
		},
	};
	vm.runInNewContext(fs.readFileSync(path.join(__dirname, "../public/js/customer_feedback.js"), "utf8"), context);
	await ready;
	return { elements, calls, context };
}

async function main() {
	const noToken = await environment({ token: "" });
	assert.equal(noToken.calls.length, 0);
	assert.equal(noToken.elements["survey-form"].hidden, true);
	const invalid = await environment({ token: "4026" });
	assert.equal(invalid.calls.length, 0);

	const open = await environment();
	assert.equal(open.calls[0].type, "POST");
	assert.equal(open.elements["survey-form"].hidden, false);
	assert.equal(open.elements["survey-ratings"].children.length, 1);
	assert.equal(open.elements["survey-reference"].textContent, "<script>customer</script> — NOTE-1");
	assert.equal(open.elements["survey-ratings"].children[0].children[1].required, true);
	const submit = open.elements["survey-form"].events.submit;
	await submit({preventDefault() {}});
	assert.equal(open.calls.length, 2);
	const payload = JSON.parse(open.calls[1].args.answers);
	assert.equal(payload.overall_performance, 4);
	assert.equal(payload.installation_note, undefined);
	assert.equal(open.elements["survey-form"].hidden, true);
	assert.match(open.elements["survey-status"].textContent, /Thank you/);

	for (const state of ["completed", "expired"]) {
		const closed = await environment({ state });
		assert.equal(closed.elements["survey-form"].hidden, true);
		assert.equal(closed.elements["survey-ratings"].children.length, 0);
		assert.equal(closed.elements["survey-reference"].textContent, "");
	}
	const failed = await environment({ failure: true });
	assert.equal(failed.elements["survey-form"].hidden, true);
	assert.match(failed.elements["survey-status"].textContent, /unavailable/);

	const retry = await environment();
	retry.context.frappe.call = async () => { throw new Error("Network error"); };
	await retry.elements["survey-form"].events.submit({preventDefault() {}});
	assert.equal(retry.elements["survey-form"].hidden, false);
	assert.equal(retry.elements["survey-submit"].disabled, false);
	assert.match(retry.elements["survey-status"].textContent, /try again/);

	const concurrent = await environment();
	let finish;
	let attempts = 0;
	concurrent.context.frappe.call = () => {
		attempts++;
		return new Promise((resolve) => { finish = resolve; });
	};
	const first = concurrent.elements["survey-form"].events.submit({preventDefault() {}});
	await concurrent.elements["survey-form"].events.submit({preventDefault() {}});
	assert.equal(attempts, 1);
	finish({ message: { status: "completed" } });
	await first;
	console.log("Customer survey page checks passed.");
}

main().catch((error) => { console.error(error); process.exitCode = 1; });
