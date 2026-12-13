// Customer page checks with a DOM stub; no live site or customer messages.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

class Element {
	constructor() {
		this.children = []; this.events = {}; this.hidden = false; this.textContent = "";
		this.value = "";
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
	getAttribute(name) { return this.attributes[name]; }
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

function switch_language(environment, language) {
	environment.elements[`survey-language-${language}`].events.click();
}

async function environment({ token = "a".repeat(43), state = "open", failure = false, questions = 1 } = {}) {
	const elements = Object.fromEntries([
		"survey-form", "survey-status", "survey-submit", "survey-reference", "survey-ratings", "survey-defects",
		"survey-language-ar", "survey-language-en", "survey-future", "survey-defects-error", "survey-future-error",
		"survey-improve", "survey-comments",
	].map((name) => [name, new Element()]));
	elements["survey-form"].hidden = true;
	for (const name of ["defects", "future"]) {
		elements[`survey-${name}-error`].hidden = true;
		elements[`survey-${name}-error`].setAttribute("data-survey-text", "required_answer");
	}
	elements["survey-defects"].value = "Apparently, defect-free";
	elements["survey-future"].value = "Yes";
	for (const [value, key] of [["", "select_answer"], ["Yes", "yes"], ["No", "no"]]) {
		const option = new Element(); option.value = value;
		option.setAttribute("data-survey-text", key);
		elements["survey-future"].appendChild(option);
	}
	const static_nodes = ["title", "intro", "rating_hint", "defects_question", "future_question", "improve_question",
		"comments_question", "privacy"].map((key) => {
		const node = new Element(); node.setAttribute("data-survey-text", key); return node;
	});
	elements["survey-submit"].setAttribute("data-survey-text", "submit");
	const root = new Element();
	root.children = [...Object.values(elements), ...static_nodes];
	root.querySelector = (selector) => elements[selector.slice(1)];
	root.querySelectorAll = () => {
		const visit = (node) => [
			...(node.getAttribute("data-survey-text") ? [node] : []), ...node.children.flatMap(visit),
		];
		return visit(root);
	};
	const calls = [];
	let ready;
	const context = {
		__: (value) => value,
		window: { location: { hash: token ? `#token=${token}` : "" } },
		URLSearchParams,
		FormData: class {
			entries() {
				const answers = {
					defects: elements["survey-defects"].value, select_1: elements["survey-future"].value,
					improve_our_performance: elements["survey-improve"].value, comments: elements["survey-comments"].value,
				};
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
			getElementById: () => root,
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
						...(questions > 2 ? [
							{fieldname: "safety_standard"}, {fieldname: "staff_performance"},
							{fieldname: "various_handling"}, {fieldname: "flexible_attitude"}, {fieldname: "no_confrontation"},
						] : []),
					],
					defects: ["Totally defective", "Major defects with a major impact on client", "Some defects & some impact on client",
						"A few defects & no significant impact on the client", "Apparently, defect-free"],
				} : { status: "completed" } };
			},
		},
	};
	vm.runInNewContext(fs.readFileSync(path.join(__dirname, "../public/js/customer_feedback.js"), "utf8"), context);
	await ready;
	return { elements, calls, context, root };
}

async function main() {
	const noToken = await environment({ token: "" });
	assert.equal(noToken.calls.length, 0);
	assert.equal(noToken.elements["survey-form"].hidden, true);
	const invalid = await environment({ token: "4026" });
	assert.equal(invalid.calls.length, 0);

	const open = await environment();
	switch_language(open, "en");
	assert.equal(open.calls[0].type, "POST");
	assert.equal(open.calls[0].silent, true);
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
	switch_language(unanswered, "en");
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
	unanswered.elements["survey-future"].value = "";
	await unanswered_form.events.submit({preventDefault() {}});
	assert.equal(unanswered.calls.length, 1, "Remaining required answers must pass translated validation");
	assert.equal(unanswered.elements["survey-future-error"].hidden, false);
	unanswered.elements["survey-future"].value = "Yes";
	await unanswered_form.events.submit({preventDefault() {}});
	assert.equal(JSON.parse(unanswered.calls[1].args.answers).communication, 3);

	for (const state of ["completed", "expired"]) {
		const closed = await environment({ state });
		assert.equal(closed.elements["survey-form"].hidden, true);
		assert.equal(closed.elements["survey-ratings"].children.length, 0);
		assert.equal(closed.elements["survey-reference"].textContent, "");
	}
	const failed = await environment({ failure: true });
	switch_language(failed, "en");
	assert.equal(failed.elements["survey-form"].hidden, true);
	assert.match(failed.elements["survey-status"].textContent, /unavailable/);

	const retry = await environment();
	switch_language(retry, "en");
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

	const bilingual = await environment({ questions: 2 });
	assert.equal(bilingual.root.attributes.lang, "ar");
	assert.equal(bilingual.root.attributes.dir, "rtl");
	assert.equal(bilingual.elements["survey-language-ar"].attributes["aria-pressed"], "true");
	assert.equal(bilingual.elements["survey-submit"].textContent, "إرسال التقييم");
	assert.equal(bilingual.elements["survey-ratings"].children[0].children[0].textContent, "الأداء العام");
	assert.match(star_choices(bilingual)[0].children[0].attributes["aria-label"], /نجوم/);
	choose_stars(bilingual, 3);
	bilingual.elements["survey-comments"].value = "خدمة ممتازة / Great service";
	bilingual.elements["survey-improve"].value = "Please call before arrival";
	bilingual.elements["survey-future"].value = "No";
	bilingual.elements["survey-defects"].value = "Some defects & some impact on client";
	const field_identity = star_choices(bilingual)[2].children[0];
	const arabic_options = bilingual.elements["survey-defects"].children.map((node) => node.textContent);
	assert.ok(arabic_options.every((label) => /[\u0600-\u06ff]/.test(label)));
	switch_language(bilingual, "en");
	assert.equal(bilingual.root.attributes.dir, "ltr");
	assert.equal(bilingual.context.document.title, "Customer Satisfaction Survey");
	assert.equal(bilingual.elements["survey-submit"].textContent, "Submit Feedback");
	assert.equal(bilingual.elements["survey-ratings"].children[0].children[0].textContent, "Overall performance");
	assert.equal(star_choices(bilingual)[2].children[0], field_identity, "Changing language must not rebuild inputs");
	assert.equal(field_identity.checked, true);
	assert.equal(field_identity.attributes["aria-label"], "3 out of 5 stars");
	assert.equal(bilingual.elements["survey-comments"].value, "خدمة ممتازة / Great service");
	assert.equal(bilingual.elements["survey-improve"].value, "Please call before arrival");
	assert.equal(bilingual.elements["survey-future"].value, "No");
	assert.equal(bilingual.elements["survey-defects"].value, "Some defects & some impact on client");
	assert.equal(bilingual.calls.length, 1, "Changing language must not make API requests");
	await bilingual.elements["survey-form"].events.submit({preventDefault() {}});
	switch_language(bilingual, "ar");
	assert.match(bilingual.elements["survey-status"].textContent, /يرجى/);
	assert.match(bilingual.elements["survey-ratings"].children[1].children[2].textContent, /النجوم/);
	choose_stars(bilingual, 4, 1);
	bilingual.elements["survey-future"].value = "";
	await bilingual.elements["survey-form"].events.submit({preventDefault() {}});
	assert.equal(bilingual.elements["survey-future-error"].hidden, false);
	assert.match(bilingual.elements["survey-future-error"].textContent, /يرجى/);
	switch_language(bilingual, "en");
	assert.equal(bilingual.elements["survey-future-error"].textContent, "Please select an answer.");
	bilingual.elements["survey-future"].value = "No";
	bilingual.elements["survey-future"].events.change();
	bilingual.elements["survey-comments"].value = "x".repeat(2001);
	await bilingual.elements["survey-form"].events.submit({preventDefault() {}});
	assert.match(bilingual.elements["survey-status"].textContent, /2,000/);
	bilingual.elements["survey-comments"].value = "خدمة ممتازة / Great service";
	switch_language(bilingual, "ar");
	await bilingual.elements["survey-form"].events.submit({preventDefault() {}});
	const bilingual_payload = JSON.parse(bilingual.calls[1].args.answers);
	assert.equal(bilingual_payload.overall_performance, 3);
	assert.equal(bilingual_payload.communication, 4);
	assert.equal(bilingual_payload.select_1, "No");
	assert.equal(bilingual_payload.defects, "Some defects & some impact on client");
	assert.equal(bilingual_payload.comments, "خدمة ممتازة / Great service");
	assert.match(bilingual.elements["survey-status"].textContent, /تم استلام/);
	switch_language(bilingual, "en");
	assert.match(bilingual.elements["survey-status"].textContent, /Thank you/);
	assert.equal(bilingual.elements["survey-form"].hidden, true);
	for (const state of ["completed", "expired"]) {
		const closed = await environment({ state });
		assert.match(closed.elements["survey-status"].textContent, /[\u0600-\u06ff]/);
		switch_language(closed, "en");
		assert.match(closed.elements["survey-status"].textContent, state === "completed" ? /Thank you/ : /expired/);
	}
	switch_language(noToken, "en");
	assert.match(noToken.elements["survey-status"].textContent, /private survey link/);
	const all_questions = await environment({ questions: 7 });
	for (const node of all_questions.root.querySelectorAll("[data-survey-text]")) {
		assert.match(node.textContent, /[\u0600-\u06ff]/, `Missing Arabic translation: ${node.getAttribute("data-survey-text")}`);
	}
	switch_language(all_questions, "en");
	for (const node of all_questions.root.querySelectorAll("[data-survey-text]")) {
		assert.ok(node.textContent && node.textContent !== node.getAttribute("data-survey-text"), "English text must not show raw keys");
	}
	const template = fs.readFileSync(path.join(__dirname, "../www/customer-feedback.html"), "utf8");
	assert.ok(!template.includes('name="completed_by"'));
	assert.ok(!template.includes('name="department"'));
	assert.ok(template.includes("novalidate"), "Custom rating errors must run before native validation");
	console.log("Customer survey page checks passed.");
}

main().catch((error) => { console.error(error); process.exitCode = 1; });
