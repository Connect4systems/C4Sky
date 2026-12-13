"""Provider-independent settings for WhatsApp integrations."""

import re

import frappe
from frappe import _
from frappe.model.document import Document

from c4sky.whatsapp import get_provider
from c4sky.whatsapp.media import allowed_hosts
from c4sky.whatsapp.phone import normalize_mobile
from c4sky.whatsapp.template import validate_template


class WhatsAppSettings(Document):
	def validate(self):
		media_max = getattr(self, "media_max_mb", None)
		if media_max is not None and not 1 <= media_max <= 50:
			frappe.throw(_("Maximum Attachment Size must be between 1 and 50 MiB."))
		try:
			allowed_hosts(getattr(self, "media_download_hosts", ""))
		except ValueError:
			frappe.throw(_("Enter exact media hostnames without URLs or wildcards."))
		if not re.fullmatch(r"[1-9][0-9]{0,2}", self.default_country_code or ""):
			frappe.throw(_("Enter a country code of 1 to 3 digits without + or leading zeros."))
		if not self.survey_link_expiry_days or self.survey_link_expiry_days < 1:
			frappe.throw(_("Survey Link Expiry Days must be greater than zero."))
		for field in ("test_mobile_number", "notification_mobile_number"):
			value = getattr(self, field, None)
			if value:
				try:
					normalize_mobile(value, self.default_country_code)
				except ValueError:
					frappe.throw(_("Enter a valid mobile number in {0}.").format(field))
		if getattr(self, "message_template", None) or self.send_on_installation_submit:
			validate_template(self.message_template)
		provider = get_provider(self)
		provider.validate_settings()
		if self.enabled:
			provider.require_credentials(require_instance=True)
			if getattr(self, "test_mode", False) and not self.test_mobile_number:
				frappe.throw(_("Test Mode requires a Test Mobile Number."))
			automated = any(getattr(self, field, False) for field in (
				"send_on_installation_submit", "notify_survey_completion", "forward_customer_replies",
			))
			if automated and self.connection_type != "QR":
				frappe.throw(_("Automated messages currently require a QR connection. Official templates are not configured."))
			if (getattr(self, "notify_survey_completion", False) or getattr(self, "forward_customer_replies", False)) and not self.notification_mobile_number:
				frappe.throw(_("Enter the Notification Mobile Number first."))
			if getattr(self, "forward_customer_replies", False) and not self.get_password("webhook_secret", raise_exception=False):
				frappe.throw(_("Use Get Webhook URL before enabling customer reply forwarding."))


def settings_for_manager():
	if "System Manager" not in frappe.get_roles():
		frappe.throw(_("Only System Managers can manage WhatsApp connections."), frappe.PermissionError)
	settings = frappe.get_single("WhatsApp Settings")
	settings.check_permission("write")
	return settings


@frappe.whitelist()
def fetch_instances():
	"""Return connection metadata only; never return credentials or account details."""
	return get_provider(settings_for_manager()).list_instances()


@frappe.whitelist()
def check_connection():
	return get_provider(settings_for_manager()).check_connection()
