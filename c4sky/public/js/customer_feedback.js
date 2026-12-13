/* global frappe, __ */
frappe.ready(async () => {
	const root = document.getElementById("customer-survey");
	if (!root) return;
	const form = root.querySelector("#survey-form");
	const status = root.querySelector("#survey-status");
	const button = root.querySelector("#survey-submit");
	// Keep the bearer token out of page requests and referrer headers.
	const token = new URLSearchParams(window.location.hash.slice(1)).get("token") || "";
	const method = "c4sky.customer_survey";
	let ratings = [];
	const rating_controls = [];
	let busy = false;

	function show_status(state) {
		form.hidden = state !== "open";
		status.textContent = state === "completed"
			? __("Thank you. Your feedback has been received. This invitation is complete.")
			: state === "expired"
				? __("This survey link has expired. Please contact the company for a new link.")
				: "";
	}

	function add_option(select, value, label) {
		const option = document.createElement("option");
		option.value = value;
		option.textContent = label;
		select.appendChild(option);
	}

	function set_rating_error(control, missing) {
		control.group.classList.toggle("has-error", missing);
		control.group.setAttribute("aria-invalid", String(missing));
		control.error.hidden = !missing;
	}

	function validate_ratings() {
		let first_missing;
		for (const control of rating_controls) {
			const missing = !control.inputs.some((input) => input.checked);
			set_rating_error(control, missing);
			if (missing && !first_missing) first_missing = control;
		}
		if (!first_missing) return true;
		status.textContent = __("Please rate the highlighted questions.");
		first_missing.group.scrollIntoView({ block: "center" });
		first_missing.inputs[0].focus({ preventScroll: true });
		return false;
	}

	form.addEventListener("submit", async (event) => {
		event.preventDefault();
		if (busy || !validate_ratings() || !form.reportValidity()) return;
		busy = true;
		button.disabled = true;
		status.textContent = __("Saving your feedback...");
		const answers = Object.fromEntries(new FormData(form).entries());
		for (const row of ratings) answers[row.fieldname] = Number(answers[row.fieldname]);
		try {
			const { message } = await frappe.call({
				method: `${method}.submit_survey`, type: "POST",
				args: { token, answers: JSON.stringify(answers) },
			});
			show_status(message.status);
		} catch (_error) {
			status.textContent = __("Your feedback could not be confirmed. Please try again.");
		} finally {
			busy = false;
			button.disabled = false;
		}
	});

	if (!/^[A-Za-z0-9_-]{43}$/.test(token)) {
		status.textContent = __("Please open the private survey link supplied for your installation.");
		return;
	}
	try {
		const { message: survey } = await frappe.call({
			method: `${method}.get_survey`, type: "POST", args: { token },
		});
		show_status(survey.status);
		if (survey.status !== "open") return;
		root.querySelector("#survey-reference").textContent =
			`${survey.customer_name || ""} — ${survey.installation_note}`;
		ratings = survey.ratings;
		const wrapper = root.querySelector("#survey-ratings");
		for (const row of ratings) {
			const group = document.createElement("fieldset");
			group.className = "survey-rating";
			const legend = document.createElement("legend");
			legend.textContent = row.label;
			const stars = document.createElement("div");
			stars.className = "survey-stars";
			const error = document.createElement("p");
			error.id = `survey-${row.fieldname}-error`;
			error.className = "survey-rating-error";
			error.textContent = __("Please select a star rating.");
			error.hidden = true;
			error.setAttribute("role", "alert");
			const control = { group, error, inputs: [], labels: [] };
			for (let value = 1; value <= 5; value++) {
				const choice = document.createElement("span");
				choice.className = "survey-star-choice";
				const input = document.createElement("input");
				input.type = "radio";
				input.className = "survey-star-input";
				input.id = `survey-${row.fieldname}-${value}`;
				input.name = row.fieldname;
				input.value = String(value);
				input.required = true;
				input.setAttribute("aria-label", __("{0} out of 5 stars", [value]));
				input.setAttribute("aria-describedby", error.id);
				const label = document.createElement("label");
				label.className = "survey-star-label";
				label.htmlFor = input.id;
				label.setAttribute("aria-hidden", "true");
				label.textContent = "★";
				input.addEventListener("change", () => {
					const selected = Number(control.inputs.find((item) => item.checked)?.value || 0);
					control.labels.forEach((item, index) => item.classList.toggle("is-selected", index < selected));
					set_rating_error(control, false);
					if (rating_controls.every((item) => item.error.hidden)) status.textContent = "";
				});
				control.inputs.push(input);
				control.labels.push(label);
				choice.append(input, label);
				stars.appendChild(choice);
			}
			rating_controls.push(control);
			group.append(legend, stars, error);
			wrapper.appendChild(group);
		}
		const defects = root.querySelector("#survey-defects");
		add_option(defects, "", __("Select an answer"));
		for (const value of survey.defects) add_option(defects, value, __(value));
	} catch (_error) {
		form.hidden = true;
		status.textContent = __("This survey is unavailable. Check the link or contact the company.");
	}
});
