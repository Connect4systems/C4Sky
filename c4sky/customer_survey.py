"""Provider-independent, token-scoped customer surveys with atomic single-use submission."""

import hashlib
import re
import secrets
from contextvars import ContextVar

import frappe
from frappe import _
from frappe.rate_limiter import rate_limit
from frappe.utils import add_days, get_datetime, get_url, now_datetime, today
from frappe.utils.password import decrypt, encrypt

INVITATION = "Customer Survey Invitation"
REPORT = "Customer Satisfaction Report"
RATINGS = {
	"safety_standard": "Safety & Quality",
	"staff_performance": "Staff professionalism in fulfilling expectations",
	"communication": "Communication & Response",
	"overall_performance": "Overall performance",
	"various_handling": "Delivery Schedule",
	"flexible_attitude": "Corrective Actions",
	"no_confrontation": "Overall Order Completion",
}
DEFECTS = (
	"Totally defective",
	"Major defects with a major impact on client",
	"Some defects & some impact on client",
	"A few defects & no significant impact on the client",
	"Apparently, defect-free",
)
TEXT_FIELDS = {"completed_by": 140, "department": 140, "improve_our_performance": 2000, "comments": 2000}
_verified_source = ContextVar("customer_survey_source", default=None)


def _require_manager(note_name):
	if not ({"System Manager", "Installation Manager"} & set(frappe.get_roles())):
		frappe.throw(_("An Installation Manager or System Manager is required."), frappe.PermissionError)
	note = frappe.get_doc("Installation Note", note_name)
	note.check_permission("read")
	return note


def _lock_note(name):
	rows = frappe.db.sql(
		"""select name, customer, customer_name, mobile, docstatus from `tabInstallation Note`
		where name=%s for update""", (name,), as_dict=True,
	)
	if not rows:
		_invalid_link()
	return rows[0]


def _invalid_link():
	frappe.throw(_("This survey link is invalid or no longer available."))


def _source_is_current(invitation, note):
	if note.docstatus != 1 or note.customer != invitation.customer:
		_invalid_link()


def _invitation_status(invitation):
	if invitation.response:
		return "completed"
	if get_datetime(invitation.expires_at) <= now_datetime():
		return "expired"
	return "open"


@frappe.whitelist(methods=["POST"])
def create_invitation(installation_note):
	"""Managers can copy an invitation for a submitted note. Nothing is sent."""
	_require_manager(installation_note)
	return issue_invitation(installation_note)


def issue_invitation(installation_note):
	"""Internal entry point for trusted background jobs; never expose as an API."""
	note = _lock_note(installation_note)
	if note.docstatus != 1 or not note.customer:
		frappe.throw(_("A submitted Installation Note with a customer is required."))
	rows = frappe.db.sql(
		"select * from `tabCustomer Survey Invitation` where installation_note=%s for update",
		(installation_note,), as_dict=True,
	)
	name = rows[0].name if rows else None
	invitation = frappe.get_doc({"doctype": INVITATION, **rows[0]}) if rows else frappe.new_doc(INVITATION)
	if name and invitation.response:
		return {"status": "completed"}
	# Reuse an active link; renew only an unused expired invitation or changed customer.
	if not name or _invitation_status(invitation) == "expired" or invitation.customer != note.customer:
		token = secrets.token_urlsafe(32)
		days = frappe.db.get_single_value("WhatsApp Settings", "survey_link_expiry_days") or 14
		invitation.update({
			"installation_note": installation_note, "customer": note.customer,
			"encrypted_token": encrypt(token), "token_hash": hashlib.sha256(token.encode()).hexdigest(),
			"expires_at": add_days(now_datetime(), int(days)),
		})
		invitation.save(ignore_permissions=True)
	else:
		token = decrypt(invitation.encrypted_token)
	return {
		"status": "open", "expires_at": invitation.expires_at, "invitation": invitation.name,
		"url": get_url("/customer-feedback") + "#token=" + token,
	}


def _lookup_token(token, lock=False):
	if not isinstance(token, str) or not re.fullmatch(r"[A-Za-z0-9_-]{43}", token):
		_invalid_link()
	token_hash = hashlib.sha256(token.encode()).hexdigest()
	name = frappe.db.get_value(INVITATION, {"token_hash": token_hash}, "installation_note")
	if not name:
		_invalid_link()
	# Every mutation locks the note first, then the invitation, in the same order.
	note = _lock_note(name) if lock else frappe.db.get_value(
		"Installation Note", name, ["name", "customer", "customer_name", "mobile", "docstatus"], as_dict=True
	)
	rows = frappe.db.sql(
		"select * from `tabCustomer Survey Invitation` where token_hash=%s" + (" for update" if lock else ""),
		(token_hash,), as_dict=True,
	)
	if not rows or not note:
		_invalid_link()
	invitation = frappe.get_doc({"doctype": INVITATION, **rows[0]})
	_source_is_current(invitation, note)
	return invitation, note


@frappe.whitelist(allow_guest=True, methods=["POST"])
@rate_limit(limit=30, seconds=60)
def get_survey(token):
	invitation, note = _lookup_token(token)
	status = _invitation_status(invitation)
	if status != "open":
		return {"status": status}
	return {
		"status": status, "customer_name": note.customer_name, "installation_note": note.name,
		"ratings": [{"fieldname": key, "label": _(label)} for key, label in RATINGS.items()],
		"defects": list(DEFECTS),
	}


def validate_answers(answers):
	if not isinstance(answers, dict):
		frappe.throw(_("Invalid survey answers."))
	allowed = set(RATINGS) | set(TEXT_FIELDS) | {"defects", "select_1"}
	if set(answers) - allowed:
		frappe.throw(_("The survey contains unsupported fields."))
	clean = {}
	for field, label in RATINGS.items():
		value = answers.get(field)
		if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= 5:
			frappe.throw(_("Please rate {0} from 1 to 5.").format(_(label)))
		# Frappe Rating stores a fraction; five stars is 1.0.
		clean[field] = value / 5
	if answers.get("defects") not in DEFECTS or answers.get("select_1") not in ("Yes", "No"):
		frappe.throw(_("Please answer the defects and future service questions."))
	for field in ("defects", "select_1"):
		clean[field] = answers[field]
	for field, maximum in TEXT_FIELDS.items():
		value = answers.get(field, "")
		if not isinstance(value, str) or len(value) > maximum:
			frappe.throw(_("A survey text answer is invalid or too long."))
		clean[field] = value.strip()
	return clean


@frappe.whitelist(allow_guest=True, methods=["POST"])
@rate_limit(limit=10, seconds=60)
def submit_survey(token, answers):
	invitation, note = _lookup_token(token, lock=True)
	status = _invitation_status(invitation)
	if status != "open":
		return {"status": status}
	if isinstance(answers, str):
		try:
			answers = frappe.parse_json(answers)
		except ValueError:
			frappe.throw(_("Invalid survey answers."))
	clean = validate_answers(answers)
	report = frappe.new_doc(REPORT)
	report.update({
		**clean, "client_company_name": note.customer, "installation_note": note.name,
		"phone_number": note.mobile, "date": today(),
	})
	context = _verified_source.set(note)
	try:
		report.insert(ignore_permissions=True)
	finally:
		_verified_source.reset(context)
	invitation.response = report.name
	invitation.responded_at = now_datetime()
	invitation.save(ignore_permissions=True)
	# Both writes commit together with the POST transaction; never commit midway.
	return {"status": "completed"}


def protect_report_insert(doc, method=None):
	"""The legacy public Web Form cannot bypass token validation."""
	source = _verified_source.get()
	if source is not None:
		doc.client_company_name = source.customer
		doc.installation_note = source.name
		doc.phone_number = source.mobile
		doc.date = today()
		return
	if frappe.session.user == "Guest" or not frappe.has_permission(REPORT, "create"):
		frappe.throw(_("Please use the private survey link supplied for your installation."), frappe.PermissionError)
	if doc.get("installation_note"):
		frappe.get_doc("Installation Note", doc.installation_note).check_permission("read")


@frappe.whitelist()
def get_result(installation_note):
	_require_manager(installation_note)
	response = frappe.db.get_value(INVITATION, {"installation_note": installation_note}, "response")
	if not response:
		return None
	report = frappe.get_doc(REPORT, response)
	if report.installation_note != installation_note:
		frappe.throw(_("This response does not belong to the selected Installation Note."), frappe.PermissionError)
	return {
		"name": report.name, "date": report.date,
		"ratings": [{"label": _(label), "value": round(float(report.get(key) or 0) * 5, 2)}
			for key, label in RATINGS.items()],
		"answers": {key: report.get(key) for key in (*TEXT_FIELDS, "defects", "select_1")},
	}
