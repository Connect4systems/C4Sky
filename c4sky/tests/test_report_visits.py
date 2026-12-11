"""Report visit capture rules with an isolated database/permission stub."""

import importlib.util
import json
import sys
import types
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import Mock, patch

APP = Path(__file__).resolve().parents[1]


class Record(dict):
	__getattr__ = dict.__getitem__
	__setattr__ = dict.__setitem__

	def set(self, field, value):
		self[field] = value


class TestReportVisits(unittest.TestCase):
	def setUp(self):
		self.logs = []
		self.now = datetime(2026, 12, 11, 17, 10)
		self.frappe = types.ModuleType("frappe")
		self.frappe._ = lambda value: value
		self.frappe.whitelist = lambda **kwargs: lambda function: function
		self.frappe.PermissionError = PermissionError
		self.frappe.session = types.SimpleNamespace(user="technician@example.com")
		self.report = Record(
			name="REPORT-001", docstatus=0, status="Ordered", company="Company", check_permission=Mock()
		)
		self.report.db_set = lambda field, value: self.report.set(field, value)
		self.frappe.get_doc = Mock(side_effect=self.get_doc)
		self.frappe.get_all = Mock(side_effect=self.get_all)
		self.frappe.db = types.SimpleNamespace(
			sql=Mock(side_effect=self.sql), get_value=Mock(return_value="EMP-001")
		)
		self.insert_error = None

		def throw(message, exception=ValueError):
			raise exception(message)

		self.frappe.throw = throw
		utils = types.ModuleType("frappe.utils")
		utils.now_datetime = lambda: self.now
		with patch.dict(sys.modules, {"frappe": self.frappe, "frappe.utils": utils}):
			spec = importlib.util.spec_from_file_location("_report_visits_test", APP / "report_visits.py")
			self.module = importlib.util.module_from_spec(spec)
			spec.loader.exec_module(self.module)

	def get_doc(self, *args, **kwargs):
		if not isinstance(args[0], dict):
			return self.report
		test = self

		class VisitLog(Record):
			def is_new(self):
				return not self.get("name")

			def insert(self, ignore_permissions=False):
				test.assertTrue(ignore_permissions)
				test.module.protect_visit_log(self)
				if test.insert_error:
					raise test.insert_error
				self.name = f"LOG-{len(test.logs) + 1}"
				test.assertNotIn(self.event_key, [log.event_key for log in test.logs])
				test.logs.append(Record(self))
				return self

		return VisitLog(args[0])

	def sql(self, query, values, as_dict=False):
		self.assertTrue(as_dict)
		self.assertIn("for update", query.lower())
		if "tabReport Visit Log" in query:
			if len(values) == 2:
				return [log for log in self.logs if (log.report_type, log.report) == values]
			return [log for log in self.logs if (log.report_type, log.report, log.captured_by) == values]
		return [Record(docstatus=self.report.docstatus, status=self.report.status)]

	def get_all(self, doctype, filters, **kwargs):
		self.assertEqual(doctype, "Report Visit Log")
		return [
			log
			for log in self.logs
			if log.report_type == filters["report_type"] and log.report == filters["report"]
		]

	def capture(self, event="departure", **overrides):
		args = dict(
			report_type="Inspection Report",
			report_name="REPORT-001",
			event=event,
			latitude=30.0444,
			longitude=31.2357,
			accuracy=8.5,
		)
		args.update(overrides)
		return self.module.capture_report_visit(**args)

	def test_sequence_records_server_time_user_employee_and_location(self):
		for event in ("departure", "arrival", "completion"):
			result = self.capture(event)
			self.assertEqual(result["event"], event)
			self.assertEqual(result["recorded_at"], self.now)
			self.assertEqual(result["captured_by"], self.frappe.session.user)
			self.assertEqual(result["employee"], "EMP-001")
			self.assertEqual(result["latitude"], 30.0444)
			self.now += timedelta(minutes=30)
		self.assertEqual(len(self.logs), 3)
		self.assertEqual(self.logs[0].report, "REPORT-001")
		self.assertEqual(len({log.event_key for log in self.logs}), 3)
		self.assertIsNone(self.module.get_report_visits("Inspection Report", "REPORT-001")["next_event"])
		self.report.check_permission.assert_any_call("read")
		self.report.check_permission.assert_any_call("write")
		self.assertFalse(self.module._creating_log.get())
		self.frappe.db.get_value.assert_called_with(
			"Employee",
			{
				"user_id": "technician@example.com",
				"status": "Active",
				"company": "Company",
			},
			"name",
		)

	def test_inspection_still_works_without_employee_mapping(self):
		self.frappe.db.get_value.return_value = None
		result = self.capture(report_type="Inspection Report")
		self.assertIsNone(result["employee"])
		self.assertEqual(result["captured_by"], "technician@example.com")
		self.assertEqual(len(self.logs), 1)

	def test_out_of_order_and_unknown_events_are_rejected(self):
		for event in ("arrival", "completion", "IN", "OUT", "unknown"):
			with self.subTest(event=event), self.assertRaises(ValueError):
				self.capture(event)
		self.capture("departure")
		with self.assertRaises(ValueError):
			self.capture("completion")

	def test_duplicate_returns_original_capture_without_overwriting(self):
		first = self.capture()
		self.now += timedelta(hours=1)
		duplicate = self.capture(latitude=31, longitude=32, accuracy=3)
		self.assertEqual(duplicate["name"], first["name"])
		self.assertEqual(duplicate["recorded_at"], first["recorded_at"])
		self.assertEqual(duplicate["latitude"], first["latitude"])
		self.assertEqual(len(self.logs), 1)

	def test_each_technician_has_an_independent_sequence(self):
		self.capture()
		self.frappe.session.user = "other@example.com"
		status = self.module.get_report_visits("Inspection Report", "REPORT-001")
		self.assertEqual(status["next_event"], "departure")
		with self.assertRaises(ValueError):
			self.capture("arrival")
		self.capture()
		self.assertEqual(len(self.logs), 2)
		self.assertNotEqual(self.logs[0].event_key, self.logs[1].event_key)

	def test_inspection_status_follows_all_listed_technician_visits(self):
		self.report.technicians = [Record(employee="EMP-001"), Record(employee="EMP-002")]
		self.capture("departure")
		self.assertEqual(self.report.status, "On Way")
		self.capture("arrival")
		self.assertEqual(self.report.status, "In Progress")
		self.capture("completion")
		self.assertEqual(self.report.status, "In Progress")
		self.frappe.session.user = "other@example.com"
		self.frappe.db.get_value.return_value = "EMP-002"
		for event in ("departure", "arrival", "completion"):
			self.capture(event)
		self.assertEqual(self.report.status, "Finished")

	def test_draft_and_submitted_inspections_cannot_capture_visits(self):
		for status, docstatus in (("Draft", 0), ("Submitted", 1)):
			self.report.status = status
			self.report.docstatus = docstatus
			with self.subTest(status=status), self.assertRaises(ValueError):
				self.capture()
			self.assertIsNone(self.module.get_report_visits("Inspection Report", "REPORT-001")["next_event"])

	def test_invalid_location_is_rejected_without_creating_log(self):
		for bad in (
			{"latitude": None},
			{"latitude": float("nan")},
			{"latitude": True},
			{"latitude": 91},
			{"longitude": -181},
			{"longitude": float("inf")},
			{"accuracy": -1},
			{"accuracy": "invalid"},
			{"accuracy": None},
		):
			with self.subTest(bad=bad), self.assertRaises(ValueError):
				self.capture(**bad)
		self.assertEqual(self.logs, [])
		self.capture(latitude=0, longitude=0, accuracy=0)
		self.assertEqual(len(self.logs), 1)

	def test_report_read_and_write_permissions_are_enforced(self):
		for permission in ("read", "write"):

			def check(requested):
				if requested == permission:
					raise PermissionError

			self.report.check_permission.side_effect = check
			with self.subTest(permission=permission), self.assertRaises(PermissionError):
				self.capture()
		self.report.check_permission.side_effect = PermissionError
		with self.assertRaises(PermissionError):
			self.module.get_report_visits("Inspection Report", "REPORT-001")
		self.assertEqual(self.logs, [])

	def test_invalid_cancelled_and_guest_requests_are_rejected(self):
		with self.assertRaises(ValueError):
			self.capture(report_type="Employee Checkin")
		with self.assertRaises(ValueError):
			self.capture(report_name="")
		self.report.docstatus = 2
		with self.assertRaises(ValueError):
			self.capture()
		self.report.docstatus = 0
		self.report.status = "Cancelled"
		with self.assertRaises(ValueError):
			self.capture()
		self.report.status = "Draft"
		self.frappe.session.user = "Guest"
		with self.assertRaises(PermissionError):
			self.capture()

	def test_manual_creation_edit_delete_and_flag_spoofing_are_blocked(self):
		for new in (True, False):
			doc = Record(is_new=lambda: new, flags={"c4sky_creating_visit_log": True})
			with self.assertRaises(PermissionError):
				self.module.protect_visit_log(doc)
		self.insert_error = RuntimeError("Insert failed")
		with self.assertRaises(RuntimeError):
			self.capture()
		self.assertFalse(self.module._creating_log.get())

	def test_only_system_managers_can_delete_logs_but_cannot_edit_captures(self):
		doc = Record(is_new=lambda: False, flags={"ignore_permissions": True})
		self.frappe.get_roles = Mock(return_value=["Installation User"])
		for roles in (["Installation User"], ["Installation Manager"], ["Projects Manager"], []):
			self.frappe.get_roles.return_value = roles
			with self.subTest(roles=roles), self.assertRaises(PermissionError):
				self.module.allow_visit_log_delete(doc, "on_trash")
		self.frappe.get_roles.return_value = ["System Manager"]
		self.module.allow_visit_log_delete(doc, "on_trash")
		with self.assertRaises(PermissionError):
			self.module.protect_visit_log(doc, "validate")

	def test_legacy_manual_time_edits_are_not_persisted(self):
		previous = Record(departure_time="16:39:32")
		doc = Record(departure_time="01:00:00", arrival_time="02:00:00", get_doc_before_save=lambda: previous)
		self.module.preserve_legacy_times(doc)
		self.assertEqual(doc.departure_time, "16:39:32")
		self.assertIsNone(doc.arrival_time)
		doc["get_doc_before_save"] = lambda: None
		self.module.preserve_legacy_times(doc)
		self.assertIsNone(doc.departure_time)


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
				for file in (specific, "report_visits.js")
			)
			self.assertEqual(script["script"], expected)


if __name__ == "__main__":
	unittest.main()
