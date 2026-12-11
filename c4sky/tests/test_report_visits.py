"""Capture validation and fixture integrity; assigned visit flows use the shared workflow suite."""

import importlib.util
import json
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

APP = Path(__file__).resolve().parents[1]


class TestReportVisits(unittest.TestCase):
	def setUp(self):
		self.frappe = types.ModuleType("frappe")
		self.frappe._ = lambda value: value
		self.frappe.whitelist = lambda **kwargs: lambda fn: fn
		self.frappe.PermissionError = PermissionError
		self.frappe.get_roles = Mock(return_value=["Installation User"])

		def throw(message, exception=ValueError):
			raise exception(message)

		self.frappe.throw = throw
		utils = types.ModuleType("frappe.utils")
		utils.now_datetime = Mock()
		with patch.dict(sys.modules, {"frappe": self.frappe, "frappe.utils": utils}):
			spec = importlib.util.spec_from_file_location("_capture_validation", APP / "report_visits.py")
			self.module = importlib.util.module_from_spec(spec)
			spec.loader.exec_module(self.module)

	def test_invalid_gps_cannot_be_used_for_capture(self):
		for lat, lon, accuracy in (
			(None, 31, 5),
			(True, 31, 5),
			(91, 31, 5),
			(30, -181, 5),
			(float("nan"), 31, 5),
			(30, 31, -1),
			(30, 31, float("inf")),
		):
			with self.subTest(location=(lat, lon, accuracy)), self.assertRaises(ValueError):
				self.module.location_values(lat, lon, accuracy)
		self.assertEqual(self.module.location_values(0, 0, 0), {"latitude": 0, "longitude": 0, "accuracy": 0})

	def test_only_controlled_insert_can_create_captures(self):
		doc = types.SimpleNamespace(is_new=lambda: True, flags={"c4sky_creating_visit_log": True})
		with self.assertRaises(PermissionError):
			self.module.protect_visit_log(doc)
		token = self.module._creating_log.set(True)
		try:
			self.module.protect_visit_log(doc)
			doc.is_new = lambda: False
			with self.assertRaises(PermissionError):
				self.module.protect_visit_log(doc)
		finally:
			self.module._creating_log.reset(token)

	def test_deletion_is_system_manager_only(self):
		for role in ("Installation User", "Installation Manager"):
			self.frappe.get_roles.return_value = [role]
			with self.assertRaises(PermissionError):
				self.module.allow_visit_log_delete(None)
		self.frappe.get_roles.return_value = ["System Manager"]
		self.module.allow_visit_log_delete(None)

	def test_legacy_times_cannot_be_forged(self):
		values = {"departure_time": "forged"}
		doc = types.SimpleNamespace(
			get_doc_before_save=lambda: {"departure_time": "original"}, set=lambda k, v: values.update({k: v})
		)
		self.module.preserve_legacy_times(doc)
		self.assertEqual(values["departure_time"], "original")
		self.assertIsNone(values["arrival_time"])


class TestReportVisitConfiguration(unittest.TestCase):
	def test_log_is_unique_read_only_and_on_both_reports(self):
		docs = json.loads((APP / "fixtures" / "01_doctype.json").read_text(encoding="utf-8"))
		by_name = {doc["name"]: doc for doc in docs}
		log = by_name["Report Visit Log"]
		fields = {field["fieldname"]: field for field in log["fields"]}
		self.assertTrue(fields["event_key"]["unique"])
		self.assertEqual(fields["report"]["fieldtype"], "Dynamic Link")
		for field in fields.values():
			self.assertTrue(field["read_only"])
		for permission in log["permissions"]:
			self.assertFalse(permission.get("create"))
			self.assertFalse(permission.get("write"))
			self.assertEqual(bool(permission.get("delete")), permission["role"] == "System Manager")
		for report_type in ("Inspection Report", "Installation Report"):
			self.assertIn("visit_tracking", {field["fieldname"] for field in by_name[report_type]["fields"]})
		for field in by_name["Inspection Report"]["fields"]:
			if field["fieldname"] in ("departure_time", "arrival_time", "completion_time"):
				self.assertTrue(field["read_only"])
				self.assertTrue(field["hidden"])
		scripts = json.loads((APP / "fixtures" / "08_client_script.json").read_text(encoding="utf-8"))
		for script in scripts:
			self.assertNotIn('frappe.new_doc("Project Attendance")', script["script"])
			self.assertNotIn('__("Checkin")', script["script"])

	def test_custom_report_client_fixtures_match_the_source_scripts(self):
		scripts = json.loads((APP / "fixtures" / "08_client_script.json").read_text(encoding="utf-8"))
		by_name = {script["name"]: script for script in scripts}
		for doctype, specific in (
			("Inspection Report", "inspection_report.js"),
			("Installation Report", "installation_report.js"),
		):
			script = by_name["C4Sky " + doctype]
			self.assertEqual(script["enabled"], 1)
			self.assertEqual(script["dt"], doctype)
			expected = "\n\n".join(
				(APP / "public" / "js" / file).read_text(encoding="utf-8")
				for file in (specific, "report_workflow.js", "report_visits.js")
			)
			self.assertEqual(script["script"], expected)


if __name__ == "__main__":
	unittest.main()
