/* global frappe */
frappe.ready(async () => {
	const root = document.getElementById("customer-survey");
	if (!root) return;
	const form = root.querySelector("#survey-form");
	const status = root.querySelector("#survey-status");
	const button = root.querySelector("#survey-submit");
	const copy = {
		ar: {
			title: "استبيان رضا العميل", intro: "شكراً لمساعدتنا على تحسين خدمتنا.",
			rating_hint: "قيّم كل بند من نجمة واحدة (ضعيف) إلى خمس نجوم (ممتاز).",
			defects_question: "عند التسليم، ما حالة الأعمال من حيث وجود عيوب؟",
			future_question: "هل ترغب في الاستعانة بخدماتنا مرة أخرى؟",
			improve_question: "كيف يمكننا تحسين أدائنا؟", comments_question: "هل لديك أي ملاحظات أخرى؟",
			privacy: "يُسمح بإرسال إجابة واحدة عبر هذا الرابط الخاص. يرجى عدم مشاركته.",
			submit: "إرسال التقييم", select_answer: "اختر إجابة", yes: "نعم", no: "لا",
			loading: "جارٍ تحميل الاستبيان...", saving: "جارٍ حفظ تقييمك...",
			completed: "شكراً لك. تم استلام تقييمك، واكتملت الإجابة عن هذا الاستبيان.",
			expired: "انتهت صلاحية رابط الاستبيان. يرجى التواصل مع الشركة للحصول على رابط جديد.",
			invalid_link: "يرجى فتح رابط الاستبيان الخاص المرسل إليك بخصوص أعمال التركيب.",
			unavailable: "الاستبيان غير متاح حالياً. يرجى التحقق من الرابط أو التواصل مع الشركة.",
			save_failed: "تعذر تأكيد استلام تقييمك. يرجى المحاولة مرة أخرى.",
			ratings_missing: "يرجى تقييم الأسئلة المحددة.", rating_required: "يرجى اختيار عدد النجوم للتقييم.",
			answers_missing: "يرجى الإجابة عن الأسئلة المحددة.", required_answer: "يرجى اختيار إجابة.",
			text_limit: "يرجى ألا تتجاوز كل ملاحظة ٢٠٠٠ حرف.", star_label: "{0} من 5 نجوم",
			safety_standard: "السلامة والجودة", staff_performance: "احترافية فريق العمل في تلبية توقعاتك",
			communication: "التواصل وسرعة الاستجابة", overall_performance: "الأداء العام",
			various_handling: "الالتزام بموعد التسليم", flexible_attitude: "الإجراءات التصحيحية ومعالجة المشكلات",
			no_confrontation: "إتمام جميع أعمال الطلب",
			defect_totally: "الأعمال بها عيوب بالكامل", defect_major: "عيوب كبيرة ذات تأثير كبير على العميل",
			defect_some: "بعض العيوب ذات تأثير على العميل", defect_few: "عيوب قليلة دون تأثير ملحوظ على العميل",
			defect_none: "لا توجد عيوب ظاهرة",
		},
		en: {
			title: "Customer Satisfaction Survey", intro: "Thank you for helping us improve our service.",
			rating_hint: "Rate each item from 1 star (poor) to 5 stars (excellent).",
			defects_question: "At handover, what was the condition of the work regarding defects?",
			future_question: "Would you like to use our services again?",
			improve_question: "How can we improve our performance?", comments_question: "Other comments",
			privacy: "This private invitation accepts one response. Please do not share the link.",
			submit: "Submit Feedback", select_answer: "Select an answer", yes: "Yes", no: "No",
			loading: "Loading survey...", saving: "Saving your feedback...",
			completed: "Thank you. Your feedback has been received. This invitation is complete.",
			expired: "This survey link has expired. Please contact the company for a new link.",
			invalid_link: "Please open the private survey link supplied for your installation.",
			unavailable: "This survey is unavailable. Check the link or contact the company.",
			save_failed: "Your feedback could not be confirmed. Please try again.",
			ratings_missing: "Please rate the highlighted questions.", rating_required: "Please select a star rating.",
			answers_missing: "Please answer the highlighted questions.", required_answer: "Please select an answer.",
			text_limit: "Please keep each comment within 2,000 characters.", star_label: "{0} out of 5 stars",
			safety_standard: "Safety & Quality", staff_performance: "Staff professionalism in fulfilling expectations",
			communication: "Communication & Response", overall_performance: "Overall performance",
			various_handling: "Delivery Schedule", flexible_attitude: "Corrective Actions",
			no_confrontation: "Overall Order Completion",
			defect_totally: "Totally defective", defect_major: "Major defects with a major impact on client",
			defect_some: "Some defects & some impact on client", defect_few: "A few defects & no significant impact on the client",
			defect_none: "Apparently, defect-free",
		},
	};
	const defect_keys = {
		"Totally defective": "defect_totally", "Major defects with a major impact on client": "defect_major",
		"Some defects & some impact on client": "defect_some", "A few defects & no significant impact on the client": "defect_few",
		"Apparently, defect-free": "defect_none",
	};
	const languages = { ar: root.querySelector("#survey-language-ar"), en: root.querySelector("#survey-language-en") };
	const required_answers = ["defects", "future"].map((name) => ({
		input: root.querySelector(`#survey-${name}`), error: root.querySelector(`#survey-${name}-error`),
	}));
	let language = "ar";
	let status_key = "loading";
	// Keep the bearer token out of page requests and referrer headers.
	const token = new URLSearchParams(window.location.hash.slice(1)).get("token") || "";
	const method = "c4sky.customer_survey";
	let ratings = [];
	const rating_controls = [];
	let busy = false;
	const text = (key) => copy[language][key] || key;

	function set_status(key) {
		status_key = key;
		status.textContent = key ? text(key) : "";
	}

	function render_language() {
		root.setAttribute("lang", language);
		root.setAttribute("dir", language === "ar" ? "rtl" : "ltr");
		document.title = text("title");
		for (const node of root.querySelectorAll("[data-survey-text]")) {
			node.textContent = text(node.getAttribute("data-survey-text"));
		}
		for (const control of rating_controls) {
			for (const input of control.inputs) input.setAttribute("aria-label", text("star_label").replace("{0}", input.value));
		}
		for (const [key, language_button] of Object.entries(languages)) {
			language_button.setAttribute("aria-pressed", String(key === language));
		}
		set_status(status_key);
	}

	for (const [key, language_button] of Object.entries(languages)) {
		language_button.addEventListener("click", () => {
			language = key;
			render_language();
		});
	}
	render_language();

	function show_status(state) {
		form.hidden = state !== "open";
		set_status(state === "open" ? "" : state);
	}

	function add_option(select, value, label) {
		const option = document.createElement("option");
		option.value = value;
		option.setAttribute("data-survey-text", label);
		option.textContent = text(label);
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
		set_status("ratings_missing");
		first_missing.group.scrollIntoView({ block: "center" });
		first_missing.inputs[0].focus({ preventScroll: true });
		return false;
	}

	function clear_validation_status() {
		if (["ratings_missing", "answers_missing"].includes(status_key) &&
			rating_controls.every((control) => control.error.hidden) && required_answers.every((control) => control.error.hidden)) {
			set_status("");
		}
	}

	for (const control of required_answers) {
		control.input.addEventListener("change", () => {
			control.input.setAttribute("aria-invalid", "false");
			control.error.hidden = true;
			clear_validation_status();
		});
	}

	function validate_answers() {
		let first_missing;
		for (const control of required_answers) {
			const missing = !control.input.value;
			control.input.setAttribute("aria-invalid", String(missing));
			control.error.hidden = !missing;
			if (missing && !first_missing) first_missing = control;
		}
		if (first_missing) {
			set_status("answers_missing");
			first_missing.input.focus();
			return false;
		}
		for (const name of ["improve", "comments"]) {
			const input = root.querySelector(`#survey-${name}`);
			if (input.value.length > 2000) {
				set_status("text_limit");
				input.focus();
				return false;
			}
		}
		return true;
	}

	form.addEventListener("submit", async (event) => {
		event.preventDefault();
		if (busy || !validate_ratings() || !validate_answers()) return;
		busy = true;
		button.disabled = true;
		set_status("saving");
		const answers = Object.fromEntries(new FormData(form).entries());
		for (const row of ratings) answers[row.fieldname] = Number(answers[row.fieldname]);
		try {
			const { message } = await frappe.call({
				method: `${method}.submit_survey`, type: "POST", silent: true,
				args: { token, answers: JSON.stringify(answers) },
			});
			show_status(message.status);
		} catch (_error) {
			set_status("save_failed");
		} finally {
			busy = false;
			button.disabled = false;
		}
	});

	if (!/^[A-Za-z0-9_-]{43}$/.test(token)) {
		set_status("invalid_link");
		return;
	}
	try {
		const { message: survey } = await frappe.call({
			method: `${method}.get_survey`, type: "POST", silent: true, args: { token },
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
			legend.setAttribute("data-survey-text", row.fieldname);
			legend.textContent = text(row.fieldname);
			const stars = document.createElement("div");
			stars.className = "survey-stars";
			const error = document.createElement("p");
			error.id = `survey-${row.fieldname}-error`;
			error.className = "survey-rating-error";
			error.setAttribute("data-survey-text", "rating_required");
			error.textContent = text("rating_required");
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
				input.setAttribute("aria-label", text("star_label").replace("{0}", String(value)));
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
					clear_validation_status();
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
		add_option(defects, "", "select_answer");
		for (const value of survey.defects) add_option(defects, value, defect_keys[value] || value);
	} catch (_error) {
		form.hidden = true;
		set_status("unavailable");
	}
});
