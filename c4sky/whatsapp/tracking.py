"""Read provider state without resending messages or inferring receipts from queue acceptance."""

from datetime import timedelta

import frappe
from frappe import _
from frappe.rate_limiter import rate_limit
from frappe.utils import now_datetime

from c4sky.whatsapp import get_provider
from c4sky.whatsapp.errors import ProviderError

ACCEPTED = ("Provider Queued", "Sent", "Delivered", "Read", "Played", "Delivery Failed")
RANK = {"Provider Queued": 0, "Sent": 1, "Delivered": 2, "Read": 3, "Played": 4}
STATES = {"pending": "Provider Queued", "queued": "Provider Queued", "processing": "Provider Queued",
	"sending": "Provider Queued", "sent": "Sent", "delivered": "Delivered", "read": "Read",
	"played": "Played", "failed": "Delivery Failed", "canceled": "Delivery Failed", "cancelled": "Delivery Failed"}


def confirmed_state(current, provider_status):
	state = STATES.get(provider_status.strip().lower())
	if not state:
		return current
	if current == "Delivery Failed":
		return state if state in ("Delivered", "Read", "Played") else current
	if state == "Delivery Failed":
		return current if RANK.get(current, -1) >= 2 else state
	return state if RANK.get(state, -1) >= RANK.get(current, -1) else current


def refresh_message_status(message_name):
	from c4sky.whatsapp.messaging import _read_log

	log = _read_log(message_name)
	if not log or log.status not in (*ACCEPTED, "Failed") or not log.provider_message_id:
		return
	settings = frappe.get_single("WhatsApp Settings")
	if not settings.enabled:
		return
	try:
		if (log.provider, log.instance_unique_name, log.connection_type) != (
			settings.provider, settings.instance_unique_name, settings.connection_type,
		):
			raise ProviderError("STATUS_CONFIGURATION_CHANGED")
		data = get_provider(settings).get_message_status(log.provider_message_id)
		log.provider_status = data["status"]
		log.status = confirmed_state(log.status, data["status"])
		if log.status in ("Provider Queued", "Sent", "Delivered", "Read", "Played"):
			log.last_error = None
		ack = data.get("ack")
		log.provider_ack = ack if type(ack) is int and -1 <= ack <= 4 else None
		for source, target in (("delivered_at", "provider_delivered_at"), ("read_at", "provider_read_at")):
			value = data.get(source)
			if isinstance(value, str) and len(value) <= 64:
				setattr(log, target, value)
		log.status_check_error = None
	except ProviderError as error:
		log.status_check_error = error.code
	except Exception:
		log.status_check_error = "STATUS_CHECK_ERROR"
	log.last_status_check_at = now_datetime()
	log.status_check_count = (log.status_check_count or 0) + 1
	log.next_status_check_at = now_datetime() + timedelta(minutes=5 if log.status_check_count < 12 else 30)
	log.save(ignore_permissions=True)


def queue_status_refreshes():
	settings = frappe.get_single("WhatsApp Settings")
	if not settings.enabled:
		return
	rows = frappe.db.sql(
		"""select name from `tabWhatsApp Message Log` where status in ('Provider Queued','Sent','Delivered')
		and provider_message_id is not null and provider_message_id!='' and creation>=%s
		and (next_status_check_at is null or next_status_check_at<=%s)
		order by coalesce(last_status_check_at,creation) asc limit 100""",
		(now_datetime() - timedelta(hours=48), now_datetime()), as_dict=True,
	)
	for row in rows:
		try:
			frappe.enqueue("c4sky.whatsapp.tracking.refresh_message_status", queue="short", message_name=row.name)
		except Exception:
			frappe.logger("whatsapp").error("Could not enqueue status check: %s", row.name)


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=10, seconds=60)
def refresh_status(message_name):
	from c4sky.c4sky.doctype.whatsapp_settings.whatsapp_settings import settings_for_manager

	settings_for_manager()
	frappe.get_doc("WhatsApp Message Log", message_name).check_permission("read")
	refresh_message_status(message_name)
	return {"message_log": message_name}
