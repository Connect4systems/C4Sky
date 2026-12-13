"""Connection permissions and provider boundary checks without a live account."""

import importlib.util
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

APP = Path(__file__).resolve().parents[1]


class TestWhatsAppSettings(unittest.TestCase):
	def setUp(self):
		self.frappe = types.ModuleType("frappe")
		self.frappe._ = lambda value: value
		self.frappe.whitelist = lambda: lambda fn: fn
		self.frappe.PermissionError = PermissionError
		self.frappe.get_roles = Mock(return_value=["System Manager"])
		self.frappe.get_single = Mock()

		def throw(message, exception=ValueError):
			raise exception(message)

		self.frappe.throw = throw
		self.requests = types.ModuleType("requests")
		self.requests.get = Mock()
		self.requests.RequestException = ConnectionError
		self.requests.get.return_value.status_code = 200
		self.settings = types.SimpleNamespace(
			provider="WaPilot", api_base_url="https://api.wapilot.net/api/v2",
			connection_type="QR", instance_unique_name="instance_sales",
			get_password=Mock(return_value="private-test-token"), check_permission=Mock(),
		)
		self.frappe.get_single.return_value = self.settings
		model = types.ModuleType("frappe.model.document")
		model.Document = object
		self.patcher = patch.dict(sys.modules, {
			"frappe": self.frappe, "requests": self.requests,
			"frappe.model": types.ModuleType("frappe.model"), "frappe.model.document": model,
		})
		self.patcher.start()
		self.addCleanup(self.patcher.stop)
		self.adapter_module = self.load("_wapilot_test", APP / "whatsapp" / "wapilot.py")
		self.provider = self.adapter_module.WaPilotProvider(self.settings)
		registry = self.load("_whatsapp_registry_test", APP / "whatsapp" / "__init__.py")
		self.registry = registry
		self.registry_patch = patch.dict(sys.modules, {"c4sky.whatsapp": registry})
		self.registry_patch.start()
		self.addCleanup(self.registry_patch.stop)
		self.controller = self.load(
			"_whatsapp_controller_test", APP / "c4sky" / "doctype" / "whatsapp_settings" / "whatsapp_settings.py"
		)

	@staticmethod
	def load(name, path):
		spec = importlib.util.spec_from_file_location(name, path)
		module = importlib.util.module_from_spec(spec)
		spec.loader.exec_module(module)
		return module

	def test_fetch_uses_token_header_and_returns_only_connection_metadata(self):
		self.requests.get.return_value.json.return_value = {
			"success": True, "instances": [{
				"instance_uniquename": "instance_sales", "instance_name": "Sales",
				"status": "WORKING", "subscription": {"paid_amount": 100}, "token": "secret",
			}],
		}
		result = self.provider.list_instances()
		self.assertEqual(result[0]["instance_uniquename"], "instance_sales")
		self.assertNotIn("subscription", result[0])
		self.assertNotIn("token", result[0])
		self.requests.get.assert_called_once_with(
			"https://api.wapilot.net/api/v2/instances",
			headers={"token": "private-test-token", "Accept": "application/json"},
			timeout=20, allow_redirects=False,
		)

	def test_untrusted_endpoint_and_numeric_instance_never_receive_token(self):
		for field, value in (("api_base_url", "https://example.com"), ("instance_unique_name", "4026")):
			with self.subTest(field=field):
				original = getattr(self.settings, field)
				setattr(self.settings, field, value)
				with self.assertRaises(ValueError):
					self.provider.check_connection()
				setattr(self.settings, field, original)
		self.settings.get_password.assert_not_called()
		self.requests.get.assert_not_called()

	def test_missing_token_never_calls_provider_api(self):
		self.settings.get_password.return_value = None
		with self.assertRaises(ValueError):
			self.provider.list_instances()
		self.requests.get.assert_not_called()

	def test_connection_check_reports_actual_state(self):
		self.requests.get.return_value.json.return_value = {
			"success": True, "instance": {"instance_name": "Sales", "session_status": "STOPPED"},
		}
		result = self.provider.check_connection()
		self.assertEqual(result["session_status"], "STOPPED")
		self.assertEqual(result["instance_uniquename"], "instance_sales")
		self.assertTrue(self.requests.get.call_args.args[0].endswith("/instances/instance_sales"))

	def test_api_errors_do_not_expose_response_or_token(self):
		for status in (301, 401, 403, 404, 429, 500):
			with self.subTest(status=status):
				self.requests.get.return_value.status_code = status
				with self.assertRaises(ValueError) as error:
					self.provider.list_instances()
				self.assertNotIn("private-test-token", str(error.exception))

	def test_network_failure_is_sanitized(self):
		self.requests.get.side_effect = ConnectionError("private-test-token")
		with self.assertRaisesRegex(ValueError, "Cannot reach WaPilot"):
			self.provider.list_instances()

	def test_malformed_api_responses_are_rejected(self):
		for payload in ([], {"success": False}, {"success": True, "instances": {}},
					{"success": True, "instances": [None]}):
			with self.subTest(payload=payload):
				self.requests.get.return_value.json.return_value = payload
				with self.assertRaises(ValueError):
					self.provider.list_instances()
		self.requests.get.return_value.json.side_effect = ValueError("bad json")
		with self.assertRaisesRegex(ValueError, "invalid JSON"):
			self.provider.list_instances()

	def test_non_manager_cannot_fetch_or_check(self):
		self.frappe.get_roles.return_value = ["Installation Manager"]
		for action in (self.controller.fetch_instances, self.controller.check_connection):
			with self.assertRaises(PermissionError):
				action()
		self.frappe.get_single.assert_not_called()
		self.requests.get.assert_not_called()

	def test_settings_write_permission_is_checked(self):
		self.controller.settings_for_manager()
		self.settings.check_permission.assert_called_once_with("write")

	def test_unknown_provider_has_no_fallback(self):
		self.settings.provider = "Other"
		with self.assertRaises(ValueError):
			self.registry.get_provider(self.settings)
		self.requests.get.assert_not_called()

	def test_automatic_sending_cannot_be_enabled_through_api(self):
		self.settings.default_country_code = "20"
		self.settings.survey_link_expiry_days = 14
		self.settings.send_on_installation_submit = 1
		with self.assertRaisesRegex(ValueError, "not available yet"):
			self.controller.WhatsAppSettings.validate(self.settings)
		self.requests.get.assert_not_called()

	def test_saving_settings_does_not_contact_provider(self):
		self.settings.default_country_code = "20"
		self.settings.survey_link_expiry_days = 14
		self.settings.send_on_installation_submit = 0
		for enabled in (0, 1):
			self.settings.enabled = enabled
			with patch.object(self.controller, "get_provider", return_value=self.provider):
				self.controller.WhatsAppSettings.validate(self.settings)
		self.requests.get.assert_not_called()


if __name__ == "__main__":
	unittest.main()
