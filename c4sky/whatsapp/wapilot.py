"""WaPilot API v2 connection discovery and idempotent text sending."""

import re
from urllib.parse import quote

import frappe
import requests
from frappe import _

from c4sky.whatsapp.errors import ProviderError

BASE_URL = "https://api.wapilot.net/api/v2"


class WaPilotProvider:
	def __init__(self, settings):
		self.settings = settings

	def validate_settings(self):
		self.settings.api_base_url = (self.settings.api_base_url or BASE_URL).strip().rstrip("/")
		if self.settings.api_base_url != BASE_URL:
			frappe.throw(_("WaPilot requires the API base URL https://api.wapilot.net/api/v2."))
		if self.settings.connection_type not in ("QR", "Official"):
			frappe.throw(_("Select QR or Official as the WaPilot connection type."))
		instance = (self.settings.instance_unique_name or "").strip()
		self.settings.instance_unique_name = instance
		if instance and (instance.isdecimal() or not re.fullmatch(r"[A-Za-z0-9_-]+", instance)):
			frappe.throw(_("Use the instance unique name returned by Fetch Instances, not a numeric ID."))

	def require_credentials(self, require_instance=False):
		self.validate_settings()
		token = self.settings.get_password("api_token", raise_exception=False)
		if not token:
			frappe.throw(_("Enter and save the API Token first."))
		if require_instance and not self.settings.instance_unique_name:
			frappe.throw(_("Select and save an Instance Unique Name first."))
		return token

	def _get(self, path):
		token = self.require_credentials()
		try:
			response = requests.get(
				f"{BASE_URL}{path}",
				headers={"token": token, "Accept": "application/json"},
				timeout=20,
				allow_redirects=False,
			)
		except requests.RequestException:
			frappe.throw(_("Cannot reach WaPilot. Check connectivity and try again."))
		if response.status_code == 401:
			frappe.throw(_("WaPilot rejected the API token. Check whether it is valid and active."))
		if response.status_code in (403, 404):
			frappe.throw(_("WaPilot instance is unavailable or this token cannot access it."))
		if response.status_code != 200:
			frappe.throw(_("WaPilot connection check failed (HTTP {0}).").format(response.status_code))
		try:
			data = response.json()
		except ValueError:
			frappe.throw(_("WaPilot returned an invalid JSON response."))
		if not isinstance(data, dict) or data.get("success") is not True:
			frappe.throw(_("WaPilot did not confirm a successful connection check."))
		return data

	@staticmethod
	def _metadata(instance):
		if not isinstance(instance, dict):
			frappe.throw(_("WaPilot returned invalid instance details."))
		return {
			key: instance.get(key)
			for key in ("instance_uniquename", "instance_name", "status", "session_status", "subscription_status")
		}

	def list_instances(self):
		instances = self._get("/instances").get("instances")
		if not isinstance(instances, list):
			frappe.throw(_("WaPilot returned an invalid instance list."))
		return [self._metadata(instance) for instance in instances]

	def check_connection(self):
		self.require_credentials(require_instance=True)
		name = self.settings.instance_unique_name
		instance = self._get(f"/instances/{quote(name, safe='')}").get("instance")
		result = self._metadata(instance)
		result["instance_uniquename"] = name
		return result

	def send_text(self, recipient, text, idempotency_key):
		# Free-form automated outreach is supported here for QR connections only.
		# Official connections need a separately configured approved Meta template.
		if self.settings.connection_type != "QR":
			raise ProviderError("OFFICIAL_TEMPLATE_REQUIRED")
		token = self.require_credentials(require_instance=True)
		try:
			response = requests.post(
				f"{BASE_URL}/{quote(self.settings.instance_unique_name, safe='')}/send-message",
				headers={"token": token, "Idempotency-Key": idempotency_key, "Accept": "application/json"},
				json={"chat_id": recipient, "text": text}, timeout=20, allow_redirects=False,
			)
		except requests.RequestException:
			raise ProviderError("NETWORK_ERROR", retryable=True) from None
		if response.status_code != 200:
			raise ProviderError(f"HTTP_{response.status_code}", retryable=response.status_code == 429 or response.status_code >= 500)
		try:
			data = response.json()
		except ValueError:
			raise ProviderError("INVALID_RESPONSE", retryable=True) from None
		if not isinstance(data, dict) or data.get("success") is not True or not isinstance(data.get("message_id"), str):
			raise ProviderError("INVALID_RESPONSE", retryable=True)
		message_id = data["message_id"]
		if not message_id or len(message_id) > 140:
			raise ProviderError("INVALID_RESPONSE", retryable=True)
		return message_id
