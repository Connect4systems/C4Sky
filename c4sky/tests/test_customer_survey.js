// Customer page checks with a DOM stub; no live site or customer messages.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

class Element {
	constructor() {
		this.children = []; this.events = {}; this.hidden = false; this.textContent = "";
		this.attributes = {};
		this.classList = {
			toggle: (name, enabled) => {
				const names = new Set((this.className || "").split(" ").filter(Boolean));
				if (enabled) names.add(name); else names.delete(name);
				this.className = [...names].join(" ");
			},
			contains: (name) => (this.className || "").split(" ").includes(name),
		};
	}
	appendChild(child) { this.children.push(child); }
	append(...children) { this.children.push(...children); }
	addEventListener(name, handler) { this.events[name] = handler; }
	setAttribute(name, value) { this.attributes[name] = value; }
	focus() { this.focused = true; }
	scrollIntoView() { this.scrolled = true; }
	reportValidity() { return this.valid !== false; }
}

function star_choices(environment, question = 0) {
	return environment.elements["survey-ratings"].children[question].children[1].children;
}

function choose_stars(environment, value, question = 0) {
	const choices = star_choices(environment, question);
	for (const choice of choices) choice.children[0].checked = Number(choice.children[0].value) === value;
	choices[value - 1].children[0].events.change();
}

async function environment({ token = "a".repeat(43), state = "open", failure = false, questions = 1 } = {}) {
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
			entries() {
				const answers = { defects: "Apparently, defect-free", select_1: "Yes" };
				for (const group of elements["survey-ratings"].children) {
					for (const choice of group.children[1].children) {
						const input = choice.children[0];
						if (input.checked) answers[input.name] = input.value;
					}
				}
				return Object.entries(answers);
			}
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
					ratings: [
						{fieldname: "overall_performance", label: "Overall performance"},
						...(questions > 1 ? [{fieldname: "communication", label: "Communication"}] : []),
					],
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
	const choices = star_choices(open);
	assert.equal(choices.length, 5);
	assert.equal(choices[0].children[0].type, "radio");
	assert.equal(choices[0].children[0].required, true);
	assert.ok(choices.every((choice) => !choice.children[0].checked));
	choose_stars(open, 4);
	assert.equal(choices.filter((choice) => choice.children[1].classList.contains("is-selected")).length, 4);
	choose_stars(open, 2);
	assert.equal(choices.filter((choice) => choice.children[1].classList.contains("is-selected")).length, 2);
	choose_stars(open, 4);
	const submit = open.elements["survey-form"].events.submit;
	await submit({preventDefault() {}});
	assert.equal(open.calls.length, 2);
	const payload = JSON.parse(open.calls[1].args.answers);
	assert.equal(payload.overall_performance, 4);
	assert.equal(payload.installation_note, undefined);
	assert.equal(payload.completed_by, undefined);
	assert.equal(payload.department, undefined);
	assert.equal(open.elements["survey-form"].hidden, true);
	assert.match(open.elements["survey-status"].textContent, /Thank you/);

	const unanswered = await environment({ questions: 2 });
	const unanswered_form = unanswered.elements["survey-form"];
	await unanswered_form.events.submit({preventDefault() {}});
	assert.equal(unanswered.calls.length, 1, "Missing ratings must not be sent to the API");
	const groups = unanswered.elements["survey-ratings"].children;
	assert.ok(groups.every((group) => group.classList.contains("has-error")));
	assert.equal(groups[0].attributes["aria-invalid"], "true");
	assert.equal(groups[0].children[2].hidden, false);
	assert.match(groups[0].children[2].textContent, /Please select a star rating/);
	assert.equal(star_choices(unanswered)[0].children[0].focused, true);
	assert.equal(groups[0].scrolled, true);
	choose_stars(unanswered, 5);
	assert.equal(groups[0].classList.contains("has-error"), false);
	assert.equal(groups[0].children[2].hidden, true);
	await unanswered_form.events.submit({preventDefault() {}});
	assert.equal(unanswered.calls.length, 1, "Every question needs a rating");
	choose_stars(unanswered, 3, 1);
	assert.equal(unanswered.elements["survey-status"].textContent, "");
	unanswered_form.valid = false;
	await unanswered_form.events.submit({preventDefault() {}});
	assert.equal(unanswered.calls.length, 1, "Remaining required answers must pass browser validation");
	unanswered_form.valid = true;
	await unanswered_form.events.submit({preventDefault() {}});
	assert.equal(JSON.parse(unanswered.calls[1].args.answers).communication, 3);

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
	choose_stars(retry, 4);
	retry.context.frappe.call = async () => { throw new Error("Network error"); };
	await retry.elements["survey-form"].events.submit({preventDefault() {}});
	assert.equal(retry.elements["survey-form"].hidden, false);
	assert.equal(retry.elements["survey-submit"].disabled, false);
	assert.match(retry.elements["survey-status"].textContent, /try again/);

	const concurrent = await environment();
	choose_stars(concurrent, 4);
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
	const template = fs.readFileSync(path.join(__dirname, "../www/customer-feedback.html"), "utf8");
	assert.ok(!template.includes('name="completed_by"'));
	assert.ok(!template.includes('name="department"'));
	assert.ok(template.includes("novalidate"), "Custom rating errors must run before native validation");
	console.log("Customer survey page checks passed.");
}

main().catch((error) => { console.error(error); process.exitCode = 1; });
