"""Provider-independent settings for WhatsApp integrations."""

import re

import frappe
from frappe import _
from frappe.model.document import Document

from c4sky.whatsapp import get_provider


class WhatsAppSettings(Document):
	def validate(self):
		if not re.fullmatch(r"[1-9][0-9]{0,2}", self.default_country_code or ""):
			frappe.throw(_("Enter a country code of 1 to 3 digits without + or leading zeros."))
		if not self.survey_link_expiry_days or self.survey_link_expiry_days < 1:
			frappe.throw(_("Survey Link Expiry Days must be greater than zero."))
		if self.send_on_installation_submit:
			frappe.throw(_("Automatic survey sending is not available yet."))
		provider = get_provider(self)
		provider.validate_settings()
		if self.enabled:
			provider.require_credentials(require_instance=True)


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
