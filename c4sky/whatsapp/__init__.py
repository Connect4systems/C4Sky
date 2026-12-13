"""Select the provider adapter without coupling business workflows to its API."""

import frappe
from frappe import _


def get_provider(settings):
	if settings.provider == "WaPilot":
		from c4sky.whatsapp.wapilot import WaPilotProvider

		return WaPilotProvider(settings)
	frappe.throw(_("The selected WhatsApp provider is not supported."))
