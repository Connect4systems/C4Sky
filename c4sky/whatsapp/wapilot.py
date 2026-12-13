"""WaPilot API v2 connection discovery. This adapter does not send messages."""

import re
from urllib.parse import quote

import frappe
import requests
from frappe import _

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
