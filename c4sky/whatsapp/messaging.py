"""Durable outbound jobs and narrowly scoped customer-reply forwarding."""

import hashlib
import json
import secrets
from datetime import timedelta
from urllib.parse import quote

import frappe
from frappe import _
from frappe.rate_limiter import rate_limit
from frappe.utils import get_datetime, get_url, now_datetime
from frappe.utils.password import decrypt, encrypt

from c4sky.whatsapp import get_provider
from c4sky.whatsapp.diagnostics import DiagnosticFailure, diagnostic_stage, diagnostic_summary
from c4sky.whatsapp.errors import ProviderError
from c4sky.whatsapp.media import describe_media, fetch_media
from c4sky.whatsapp.phone import normalize_mobile
from c4sky.whatsapp.template import validate_template

LOG = "WhatsApp Message Log"
WEBHOOK_HANDLER_VERSION = "5"
INVITE_PURPOSES = ("Survey Invitation", "Test Survey")
GATES = {"Survey Invitation": "send_on_installation_submit", "Survey Completion": "notify_survey_completion",
	"Customer Reply": "forward_customer_replies", "Customer Attachment": "forward_customer_replies",
	"Attachment Notice": "forward_customer_replies"}
RATING_LABELS = {
	"safety_standard": "السلامة والجودة", "staff_performance": "احترافية الفريق",
	"communication": "التواصل والاستجابة", "overall_performance": "الأداء العام",
	"various_handling": "موعد التسليم", "flexible_attitude": "معالجة المشكلات",
	"no_confrontation": "إتمام الأعمال",
}


def _log_name(purpose, source):
	identity = f"{frappe.local.site}|{purpose}|{source}"
	return "WA-" + hashlib.sha256(identity.encode()).hexdigest()[:40]


def _enqueue_safely(name):
	try:
		frappe.enqueue("c4sky.whatsapp.messaging.send_message", queue="short", message_name=name)
	except Exception:
		# The committed outbox row is recovered by the scheduler if Redis is unavailable.
		frappe.logger("whatsapp").error("Outbox job could not be enqueued: %s", name)


def _record(settings, purpose, source, note=None, report=None, payload=None):
	name = _log_name(purpose, source)
	if frappe.db.exists(LOG, name):
		return name
	log = frappe.new_doc(LOG)
	log.update({
		"name": name, "purpose": purpose, "installation_note": note,
		"status": "Pending", "attempts": 0, "retryable": 0,
		"satisfaction_report": report, "test_mode": purpose == "Test Survey" or bool(settings.test_mode),
		"provider": settings.provider, "instance_unique_name": settings.instance_unique_name,
		"connection_type": settings.connection_type,
	})
	if payload:
		log.encrypted_message = encrypt(json.dumps(payload, ensure_ascii=False))
		log.related_message_log = payload.get("related_log")
		if payload.get("media"):
			log.reply_kind = payload["media"].get("kind")
	log.insert(ignore_permissions=True, ignore_if_duplicate=True, set_name=name)
	frappe.db.after_commit.add(lambda: _enqueue_safely(name))
	return name


def _event(purpose, source, note, report=None):
	# Never allow an integration fault to undo the business document transaction.
	frappe.db.savepoint("whatsapp_event")
	try:
		settings = frappe.get_single("WhatsApp Settings")
		if settings.enabled and settings.get(GATES[purpose]):
			_record(settings, purpose, source, note=note, report=report)
	except Exception:
		frappe.db.rollback(save_point="whatsapp_event")
		frappe.logger("whatsapp").error("Could not record %s event for %s", purpose, note)


def on_installation_submit(doc, method=None):
	_event("Survey Invitation", doc.name, doc.name)


def on_survey_response(doc, method=None):
	from c4sky.customer_survey import _verified_source

	if _verified_source.get() is not None:
		_event("Survey Completion", doc.name, doc.installation_note, report=doc.name)


def _read_log(name):
	rows = frappe.db.sql("select * from `tabWhatsApp Message Log` where name=%s for update", (name,), as_dict=True)
	return frappe.get_doc({"doctype": LOG, **rows[0]}) if rows else None


def _is_paused(log, settings):
	return not settings.enabled or (log.purpose in GATES and not settings.get(GATES[log.purpose]))


def _prepare_payload(log, settings):
	if log.encrypted_message:
		with diagnostic_stage("DECRYPT_PAYLOAD"):
			return json.loads(decrypt(log.encrypted_message))
	with diagnostic_stage("LOAD_INSTALLATION_NOTE"):
		note = frappe.get_doc("Installation Note", log.installation_note)
	if note.docstatus != 1:
		raise ProviderError("NOTE_NOT_SUBMITTED")
	prefix = "[TEST / اختبار]\n" if log.test_mode else ""
	log.original_recipient = note.get("mobile")
	if log.purpose in INVITE_PURPOSES:
		with diagnostic_stage("LOAD_SURVEY_CODE"):
			from c4sky.customer_survey import issue_invitation

		with diagnostic_stage("CREATE_SURVEY_INVITATION"):
			invitation = issue_invitation(note.name)
			log.invitation = invitation.get("invitation")
		if invitation["status"] == "completed":
			raise ProviderError("SURVEY_ALREADY_COMPLETED")
		with diagnostic_stage("VALIDATE_TEMPLATE"):
			validate_template(settings.message_template)
		with diagnostic_stage("RENDER_INVITATION_TEXT"):
			text = prefix + settings.message_template.format(
				customer_name=note.customer_name or note.customer, installation_note=note.name, survey_link=invitation["url"],
			)
		recipient = settings.test_mobile_number if log.test_mode else note.mobile
	else:
		with diagnostic_stage("LOAD_SATISFACTION_REPORT"):
			report = frappe.get_doc("Customer Satisfaction Report", log.satisfaction_report)
		if report.installation_note != note.name or report.client_company_name != note.customer:
			raise ProviderError("RESPONSE_SOURCE_CHANGED")
		with diagnostic_stage("RENDER_COMPLETION_TEXT"):
			ratings = "\n".join(f"{label}: {round(float(report.get(field) or 0) * 5, 1)} / 5" for field, label in RATING_LABELS.items())
			text = (f"{prefix}تم استلام استبيان رضا العميل\nالعميل: {note.customer_name or note.customer}\n"
				f"أمر التركيب: {note.name}\n{ratings}\nعرض النتيجة داخل النظام:\n"
				f"{get_url('/app/installation-note/' + quote(note.name, safe=''))}")
		recipient = settings.notification_mobile_number
	with diagnostic_stage("NORMALIZE_RECIPIENT"):
		return {"chat_id": normalize_mobile(recipient, settings.default_country_code), "text": text}


def _record_diagnostic(message_name, failure):
	try:
		frappe.logger("whatsapp").error(diagnostic_summary(message_name, failure))
	except Exception:
		# Diagnostics must not replace the original failure if the logger is down.
		pass


def _finish(log, status, error=None, retryable=False):
	log.status = status
	log.last_error = error
	log.retryable = bool(retryable)
	log.next_retry_at = now_datetime() + timedelta(minutes=2 ** min(log.attempts or 0, 4)) if retryable else None
	log.save(ignore_permissions=True)


def _attachment_notice(log, settings, payload, error_code):
	"""Use a SEPARATE idempotency key; never replace an uncertain media upload."""
	if log.purpose != "Customer Attachment" or not payload:
		return
	text = ("تعذر تحويل المرفق أو تأكيد استلامه. يرجى مراجعة العميل.\n"
		f"السبب: {error_code}\n{payload.get('caption', '')}")[:4096]
	_record(settings, "Attachment Notice", log.name, note=log.installation_note,
		payload={"chat_id": payload["chat_id"], "text": text, "related_log": log.name})


def send_message(message_name):
	"""Background-job entry point. Persist an immutable payload before network I/O."""
	log = _read_log(message_name)
	if not log or log.status in ("Provider Queued", "Sent", "Delivered", "Read", "Played", "Delivery Failed", "Skipped"):
		return
	if log.status == "Sending" and log.last_attempt_at and get_datetime(log.last_attempt_at) > now_datetime() - timedelta(minutes=5):
		return
	if log.status == "Sending" and (log.attempts or 0) >= 3:
		_finish(log, "Failed", "UNCERTAIN_PROVIDER_RESULT")
		if log.purpose == "Customer Attachment":
			settings = frappe.get_single("WhatsApp Settings")
			_attachment_notice(log, settings, json.loads(decrypt(log.encrypted_message)), "UNCERTAIN_PROVIDER_RESULT")
		return
	settings = frappe.get_single("WhatsApp Settings")
	if _is_paused(log, settings):
		_finish(log, "Paused", "SETTINGS_DISABLED")
		return
	if log.purpose == "Survey Invitation" and settings.test_mode and not log.test_mode:
		_finish(log, "Skipped", "TEST_MODE_CHANGED")
		return
	if (log.provider, log.instance_unique_name, log.connection_type) != (
		settings.provider, settings.instance_unique_name, settings.connection_type,
	):
		_finish(log, "Failed", "PROVIDER_CONFIGURATION_CHANGED")
		return
	payload = None
	try:
		with diagnostic_stage("PREPARE_MESSAGE"):
			payload = _prepare_payload(log, settings)
		with diagnostic_stage("VALIDATE_SOURCE"):
			# Re-check source status even on retries of a frozen request.
			if log.installation_note and frappe.db.get_value("Installation Note", log.installation_note, "docstatus") != 1:
				raise ProviderError("NOTE_NOT_SUBMITTED")
			if log.invitation and log.purpose in INVITE_PURPOSES:
				state = frappe.db.get_value("Customer Survey Invitation", log.invitation,
					["customer", "expires_at", "response"], as_dict=True)
				if not state or get_datetime(state.expires_at) <= now_datetime():
					raise ProviderError("SURVEY_LINK_EXPIRED")
				if state.response:
					raise ProviderError("SURVEY_ALREADY_COMPLETED")
				source = frappe.get_doc("Installation Note", log.installation_note)
				if source.customer != state.customer:
					raise ProviderError("SOURCE_CUSTOMER_CHANGED")
		with diagnostic_stage("VALIDATE_PAYLOAD"):
			is_media = log.purpose == "Customer Attachment"
			if not isinstance(payload, dict) or (not is_media and (not isinstance(payload.get("text"), str) or not 1 <= len(payload["text"]) <= 4096)):
				raise ProviderError("MESSAGE_TOO_LONG_OR_EMPTY")
			log.recipient = normalize_mobile(payload["chat_id"], settings.default_country_code)
			payload["chat_id"] = log.recipient
		media = None
		if is_media:
			with diagnostic_stage("FETCH_CUSTOMER_MEDIA"):
				if not settings.get("forward_media_replies"):
					raise ProviderError("MEDIA_FORWARDING_DISABLED")
				media = fetch_media(payload["media"], settings)
				log.reply_kind = media["kind"]
				log.media_filename = media["filename"]
		with diagnostic_stage("ENCRYPT_PAYLOAD"):
			log.encrypted_message = encrypt(json.dumps(payload, ensure_ascii=False))
		with diagnostic_stage("SAVE_SEND_ATTEMPT"):
			log.status = "Sending"
			log.attempts = (log.attempts or 0) + 1
			log.last_attempt_at = now_datetime()
			log.save(ignore_permissions=True)
		# This worker runs only after the source transaction. Commit before the API
		# so crash recovery can retry the SAME request with the SAME idempotency key.
		with diagnostic_stage("COMMIT_SEND_ATTEMPT"):
			frappe.db.commit()
		with diagnostic_stage("SEND_TO_PROVIDER"):
			provider = get_provider(settings)
			log.provider_message_id = (provider.send_media(log.recipient, media, payload.get("caption"), log.name)
				if is_media else provider.send_text(log.recipient, payload["text"], log.name))
		with diagnostic_stage("SAVE_PROVIDER_RESULT"):
			_finish(log, "Provider Queued")
	except ProviderError as error:
		_finish(log, "Failed", error.code, retryable=error.retryable)
		if not error.retryable or (log.attempts or 0) >= 3:
			_attachment_notice(log, settings, payload, error.code)
	except Exception as error:
		failure = error if isinstance(error, DiagnosticFailure) else DiagnosticFailure("SEND_MESSAGE", error)
		_record_diagnostic(log.name, failure)
		_finish(log, "Failed", failure.code)
		_attachment_notice(log, settings, payload, failure.code)


def dispatch_pending():
	"""Recover lost queue jobs and bounded transient failures, including crashed sends."""
	now = now_datetime()
	rows = frappe.db.sql(
		"""select name from `tabWhatsApp Message Log` where
		status in ('Pending','Paused') or
		(status='Failed' and retryable=1 and attempts<3 and next_retry_at<=%s) or
		(status='Sending' and last_attempt_at<%s)
		order by creation asc limit 100""", (now, now - timedelta(minutes=5)), as_dict=True,
	)
	for row in rows:
		_enqueue_safely(row.name)


@frappe.whitelist(methods=["POST"])
def send_test_survey(installation_note):
	from c4sky.c4sky.doctype.whatsapp_settings.whatsapp_settings import settings_for_manager
	from c4sky.customer_survey import _require_manager

	settings = settings_for_manager()
	note = _require_manager(installation_note)
	if not settings.enabled or note.docstatus != 1:
		frappe.throw(_("Enable WhatsApp and select a submitted Installation Note first."))
	if settings.connection_type != "QR":
		frappe.throw(_("Automated messages currently require a QR connection."))
	settings.get_password("api_token")
	# No production destination fallback, even if Test Mode is unchecked.
	normalize_mobile(settings.test_mobile_number, settings.default_country_code)
	return {"message_log": _record(settings, "Test Survey", note.name, note=note.name)}


@frappe.whitelist(methods=["POST"])
def retry_message(message_name):
	from c4sky.c4sky.doctype.whatsapp_settings.whatsapp_settings import settings_for_manager

	settings_for_manager()
	log = _read_log(message_name)
	if not log or log.status not in ("Failed", "Paused"):
		frappe.throw(_("Only failed or paused messages can be retried."))
	_finish(log, "Pending")
	frappe.db.after_commit.add(lambda: _enqueue_safely(log.name))
	return {"message_log": log.name}


@frappe.whitelist(methods=["POST"])
def get_webhook_url():
	from c4sky.c4sky.doctype.whatsapp_settings.whatsapp_settings import settings_for_manager

	settings = settings_for_manager()
	key = settings.get_password("webhook_secret", raise_exception=False)
	if not key:
		key = secrets.token_urlsafe(32)
		settings.webhook_secret = key
		settings.save()
	return get_url("/api/method/c4sky.whatsapp.messaging.receive_webhook") + "?key=" + key


def parse_incoming(payload, instance):
	"""Accept the documented envelope and WaPilot's observed flat QR payload."""
	return _parse_incoming(payload, instance)[0]


def _direction(value):
	if isinstance(value, bool):
		return value
	if type(value) is int and value in (0, 1):
		return bool(value)
	if isinstance(value, str):
		value = value.strip().lower()
		if value in ("true", "1"):
			return True
		if value in ("false", "0"):
			return False
	return None


def _parse_incoming(payload, instance):
	"""Return a fixed diagnostic reason, never include rejected data in responses."""
	if not isinstance(payload, dict):
		return None, "unsupported_payload"
	containers = []
	message = payload
	documented = False
	# Unwrap only known object envelopes; never guess which of two messages to use.
	for _depth in range(5):
		if not isinstance(message, dict):
			return None, "unsupported_message_shape"
		containers.append(message)
		if documented:
			break
		wrappers = [key for key in ("message", "payload", "data") if key in message]
		if len(wrappers) > 1 or (wrappers and any(key in message for key in ("phone", "body", "chat_id", "text"))):
			return None, "ambiguous_payload"
		if not wrappers:
			break
		key = wrappers[0]
		documented = key == "message"
		message = message[key]
	else:
		return None, "envelope_too_deep"
	inbound = False
	unknown_direction = False
	for data in containers:
		# Validate metadata and direction on every envelope, including the leaf.
		if "event" in data and data["event"] != "message":
			return None, "unsupported_event"
		if "instance_id" in data and data["instance_id"] != instance:
			return None, "instance_mismatch"
		if isinstance(data.get("id"), str) and data["id"].startswith("true_"):
			return None, "outgoing_message"
		for key in ("fromMe", "from_me", "is_from_me"):
			if key not in data:
				continue
			direction = _direction(data[key])
			if direction is True:
				return None, "outgoing_message"
			inbound = inbound or direction is False
			unknown_direction = unknown_direction or direction is None
		for key in ("from", "to", "chatId", "chat_id"):
			chat = data.get(key)
			if isinstance(chat, str) and chat.endswith(("@g.us", "@broadcast", "@newsletter")):
				return None, "group_or_broadcast"
		if data.get("participant"):
			return None, "group_or_broadcast"
	if documented:
		if not any(data.get("event") == "message" for data in containers[:-1]) or not any(
			data.get("instance_id") == instance for data in containers[:-1]
		):
			return None, "unsupported_message_shape"
		sender, text = message.get("chat_id"), message.get("text")
	else:
		# A LID is never a phone number; only the separate phone field is used.
		sender, text = message.get("phone"), message.get("body")
	if unknown_direction or (not documented and not inbound):
		return None, "unknown_direction"
	message_id = message.get("id")
	if not isinstance(message_id, str) or not 1 <= len(message_id) <= 255:
		return None, "invalid_message_id"
	media = describe_media(message)
	if (not isinstance(text, str) or not text.strip()) and not media:
		return None, "empty_or_nontext_message"
	if message_id.startswith("true_"):
		return None, "outgoing_message"
	try:
		sender = normalize_mobile(sender)
	except ValueError:
		return None, "invalid_sender_phone"
	event = {"id": message_id, "sender": sender, "text": text[:3000] if isinstance(text, str) else ""}
	if media:
		event["media"] = media
	return event, None


def _read_webhook_payload():
	# Read the cached ORIGINAL bytes, not an already-decoded/mutated JSON object.
	# Frappe may have parsed the body earlier; get_data(cache=True) reuses its bytes.
	raw = frappe.request.get_data(cache=True)
	if len(raw) > 65536:
		frappe.throw(_("Webhook payload is too large."))
	if not raw:
		return None, None
	try:
		return json.loads(raw), None
	except (ValueError, UnicodeError, RecursionError):
		return None, "invalid_json"


def _webhook_result(status, reason, payload_format=None):
	result = {"status": status, "reason": reason, "handler_version": WEBHOOK_HANDLER_VERSION}
	if payload_format:
		result["payload_format"] = payload_format
	return result


def _payload_format(payload):
	if isinstance(payload, dict):
		return "json_object"
	if isinstance(payload, list):
		return "json_array"
	if isinstance(payload, str):
		return "json_string"
	if getattr(frappe.request, "mimetype", None) in ("application/x-www-form-urlencoded", "multipart/form-data"):
		return "form_data"
	return "empty_or_non_json"


@frappe.whitelist(allow_guest=True, methods=["POST"])
@rate_limit(limit=120, seconds=60)
def receive_webhook(key=None, **kwargs):
	settings = frappe.get_single("WhatsApp Settings")
	# Read the credential from the URL, never let body fields override it.
	supplied = frappe.request.args.get("key", "")
	secret = settings.get_password("webhook_secret", raise_exception=False) or ""
	if not secret or not isinstance(supplied, str) or not secrets.compare_digest(secret, supplied):
		frappe.throw(_("Invalid webhook credential."), frappe.PermissionError)
	if not settings.enabled:
		return _webhook_result("ignored", "whatsapp_disabled")
	if not settings.forward_customer_replies:
		return _webhook_result("ignored", "forwarding_disabled")
	if settings.provider != "WaPilot":
		return _webhook_result("ignored", "provider_mismatch")
	if (frappe.request.content_length or 0) > 65536:
		frappe.throw(_("Webhook payload is too large."))
	payload, read_error = _read_webhook_payload()
	if read_error:
		return _webhook_result("ignored", read_error, _payload_format(payload))
	event, reason = _parse_incoming(payload, settings.instance_unique_name)
	if not event:
		return _webhook_result("ignored", reason, _payload_format(payload))
	target = normalize_mobile(settings.notification_mobile_number, settings.default_country_code)
	if event["sender"] == target:
		return _webhook_result("ignored", "notification_sender")
	source = f"{settings.instance_unique_name}:{event['id']}"
	if frappe.db.exists(LOG, _log_name("Customer Reply", source)):
		return _webhook_result("ignored", "duplicate_message")
	rows = frappe.db.sql(
		"""select installation_note, encrypted_message, provider_message_id from `tabWhatsApp Message Log`
		where purpose in ('Survey Invitation','Test Survey') and status in ('Provider Queued','Sent','Delivered','Read','Played')
		and recipient=%s and instance_unique_name=%s order by creation desc limit 6""",
		(event["sender"], settings.instance_unique_name), as_dict=True,
	)
	if not rows:
		return _webhook_result("ignored", "no_matching_invitation")
	for row in rows:
		if row.provider_message_id == event["id"] or json.loads(decrypt(row.encrypted_message)).get("text", "")[:3000] == event["text"]:
			return _webhook_result("ignored", "outgoing_echo")
	notes = list(dict.fromkeys(row.installation_note for row in rows if row.installation_note))
	reference = notes[0] if len(notes) == 1 else "أكثر من طلب محتمل: " + ", ".join(notes)
	text = f"رد وارد من العميل\nرقم المرسل: {event['sender']}\nمرجع التركيب: {reference}\nنص الرد:\n{event['text']}"
	media = event.get("media")
	if media:
		kind = {"image": "صورة", "voice": "رسالة صوتية", "file": "ملف"}.get(media["kind"], "مرفق غير مدعوم")
		text += f"\nنوع المرفق: {kind}"
		if not settings.get("forward_media_replies"):
			text += "\nتحويل المرفقات غير مفعّل؛ يرجى مراجعة العميل لاستلام المرفق."
	parent = _record(settings, "Customer Reply", source,
		note=notes[0] if len(notes) == 1 else None, payload={"chat_id": target, "text": text[:4096]})
	if media and settings.get("forward_media_replies"):
		_record(settings, "Customer Attachment", source, note=notes[0] if len(notes) == 1 else None,
			payload={"chat_id": target, "media": media, "caption": text[:2000], "related_log": parent})
	return _webhook_result("accepted", "reply_queued")


@frappe.whitelist()
def delivery_status(installation_note):
	from c4sky.customer_survey import _require_manager

	_require_manager(installation_note)
	return frappe.get_all(LOG, filters={"installation_note": installation_note},
		fields=["name", "purpose", "recipient", "status", "attempts", "last_error", "creation"],
		order_by="creation desc", limit_page_length=30)
