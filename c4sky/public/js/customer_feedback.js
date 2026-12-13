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

	form.addEventListener("submit", async (event) => {
		event.preventDefault();
		if (busy || !form.reportValidity()) return;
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
			const group = document.createElement("div");
			group.className = "form-group";
			const label = document.createElement("label");
			label.htmlFor = `survey-${row.fieldname}`;
			label.textContent = row.label;
			const select = document.createElement("select");
			select.className = "form-control";
			select.id = label.htmlFor;
			select.name = row.fieldname;
			select.required = true;
			add_option(select, "", __("Select a rating"));
			for (let value = 1; value <= 5; value++) add_option(select, String(value), String(value));
			group.append(label, select);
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
