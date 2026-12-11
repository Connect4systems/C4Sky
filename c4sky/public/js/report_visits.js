/* global c4sky */
frappe.provide("c4sky.report_visits");

(() => {
	if (c4sky.report_visits.initialized) return;
	const labels = {
		departure: __("بدء التحرك من الشركة"),
		arrival: __("الوصول لموقع العميل"),
		completion: __("الانتهاء من العمل"),
	};
	const group = __("الزيارة");
	const escape = (value) => frappe.utils.escape_html(String(value ?? ""));
	const date = (value) => value ? frappe.datetime.str_to_user(value) : __("لم يتم التسجيل");

	function map_link(log) {
		const coordinates = `${Number(log.latitude)},${Number(log.longitude)}`;
		const url = `https://www.google.com/maps?q=${encodeURIComponent(coordinates)}`;
		return `<a href="${url}" target="_blank" rel="noopener noreferrer">${escape(__("فتح الموقع"))}</a>
			<span class="text-muted">(${escape(coordinates)}) · ±${escape(log.accuracy)} ${escape(__("متر"))}</span>`;
	}

	function render(logs) {
		const current = logs.filter((log) => log.captured_by === frappe.session.user);
		const personal = Object.keys(labels).map((event) => {
			const log = current.find((row) => row.event === event);
			return `<div class="form-group">
				<label class="control-label">${escape(labels[event])}</label>
				<input class="form-control" type="text" readonly
					aria-label="${escape(labels[event])}" value="${escape(date(log?.recorded_at))}">
				${log ? `<div class="help-box small">${map_link(log)}</div>` : ""}
			</div>`;
		}).join("");
		const history = logs.length ? `<div class="table-responsive"><table class="table table-bordered">
			<thead><tr><th>${escape(__("الفني / المستخدم"))}</th><th>${escape(__("الحدث"))}</th>
			<th>${escape(__("التاريخ والوقت"))}</th><th>${escape(__("الموقع ودقة GPS"))}</th></tr></thead>
			<tbody>${logs.map((log) => `<tr><td>${escape(log.employee || log.captured_by)}</td>
				<td>${escape(labels[log.event] || log.event)}</td><td>${escape(date(log.recorded_at))}</td>
				<td>${map_link(log)}</td></tr>`).join("")}</tbody></table></div>` : "";
		return `<div><p class="text-muted">${escape(__("سجل زيارتك — الوقت والموقع يتم تسجيلهما تلقائياً ولا يمكن تعديلهما."))}</p>
			${personal}${history}</div>`;
	}

	function current_location() {
		return new Promise((resolve, reject) => {
			if (!navigator.geolocation) {
				reject(new Error(__("تحديد الموقع غير متاح. استخدم متصفحاً يدعم الموقع عبر HTTPS.")));
				return;
			}
			navigator.geolocation.getCurrentPosition(
				(position) => resolve(position.coords),
				(error) => reject(new Error({
					1: __("اسمح للمتصفح بالوصول إلى الموقع ثم أعد المحاولة. لم يتم تسجيل الحدث."),
					2: __("تعذر تحديد موقعك. تأكد من تشغيل GPS ثم أعد المحاولة."),
					3: __("انتهت مهلة تحديد الموقع. أعد المحاولة."),
				}[error.code] || __("تعذر تحديد الموقع. أعد المحاولة."))),
				{ enableHighAccuracy: true, maximumAge: 0, timeout: 20000 }
			);
		});
	}

	async function capture(frm, event, button) {
		if (frm._c4sky_visit_busy) return;
		if (frm.is_new() || frm.is_dirty()) {
			frappe.msgprint(__("احفظ التقرير قبل تسجيل الزيارة."));
			return;
		}
		const report_name = frm.doc.name;
		frm._c4sky_visit_busy = true;
		button?.prop("disabled", true);
		try {
			const coords = await current_location();
			if (frm.doc.name !== report_name) return;
			if (frm.is_dirty()) {
				frappe.msgprint(__("احفظ تغييرات التقرير ثم أعد تسجيل الزيارة."));
				return;
			}
			await frappe.call({
				method: "c4sky.report_visits.capture_report_visit",
				args: {
					report_type: frm.doctype, report_name, event,
					latitude: coords.latitude, longitude: coords.longitude, accuracy: coords.accuracy,
				},
				freeze: true,
				freeze_message: __("جاري تسجيل الوقت والموقع..."),
			});
			if (frm.doc.name === report_name) {
				if (frm.doctype === "Installation Report") await frm.reload_doc();
				else await refresh(frm);
			}
		} catch (error) {
			if (error.message) frappe.msgprint(escape(error.message));
		} finally {
			frm._c4sky_visit_busy = false;
			button?.prop("disabled", false);
		}
	}

	async function refresh(frm) {
		for (const label of Object.values(labels)) frm.remove_custom_button(label, group);
		const wrapper = frm.fields_dict.visit_tracking?.$wrapper;
		if (!wrapper) return;
		const generation = (frm._c4sky_visit_generation || 0) + 1;
		frm._c4sky_visit_generation = generation;
		if (frm.is_new()) {
			wrapper.html(`<p class="text-muted">${escape(__("احفظ التقرير لبدء تسجيل الوقت والموقع."))}</p>`);
			return;
		}
		wrapper.html(`<p class="text-muted">${escape(__("جاري تحميل سجل الزيارة..."))}</p>`);
		const report_name = frm.doc.name;
		try {
			const { message } = await frappe.call({
				method: "c4sky.report_visits.get_report_visits",
				args: { report_type: frm.doctype, report_name },
			});
			if (frm.doc.name !== report_name || frm._c4sky_visit_generation !== generation) return;
			wrapper.html(render(message.logs));
			if (message.technician) {
				const row = message.technician;
				wrapper.prepend(`<p><strong>${escape(__("Current visit"))}: ${escape(__(row.visit_status))}</strong><br>
					${escape(__("Site Start"))}: ${escape(date(row.site_start))} · ${escape(__("Site Finish"))}: ${escape(date(row.site_finish))}<br>
					${escape(__("Working Hours"))}: ${escape(row.site_finish ? row.working_hours : "—")} · ${escape(__("Travel Time (hours)"))}: ${escape(row.site_start ? row.travel_time : "—")} · ${escape(__("Total Time (hours)"))}: ${escape(row.site_finish ? row.total_time : "—")}
					${row.manually_corrected ? `<br>${escape(__("Manually corrected. Original GPS captures are listed below."))}` : ""}</p>`);
			}
			if (message.next_event && (frm.doctype === "Installation Report" || frm.perm?.[0]?.write) && frm.doc.docstatus !== 2 && frm.doc.status !== "Cancelled") {
				const button = frm.add_custom_button(labels[message.next_event], () => capture(frm, message.next_event, button), group);
			}
		} catch (error) {
			if (frm.doc.name === report_name && frm._c4sky_visit_generation === generation) {
				wrapper.html(`<p class="text-danger">${escape(__("تعذر تحميل سجل الزيارة. أعد تحميل التقرير للمحاولة مرة أخرى."))}</p>`);
			}
		}
	}

	c4sky.report_visits.refresh = refresh;
	c4sky.report_visits.initialized = true;
	for (const doctype of ["Inspection Report", "Installation Report"]) {
		frappe.ui.form.on(doctype, { refresh });
	}
})();
