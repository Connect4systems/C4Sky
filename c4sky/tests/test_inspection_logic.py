"""Inspection rules checked without connecting to a Frappe site."""

import importlib.util
import json
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

APP = Path(__file__).resolve().parents[1]


class Record(dict):
	def __getattr__(self, name):
		return self[name]


class TestInspectionLogic(unittest.TestCase):
	def setUp(self):
		self.frappe = types.ModuleType("frappe")
		self.frappe._ = lambda value: value
		self.frappe.whitelist = lambda **kwargs: lambda function: function
		self.frappe.PermissionError = PermissionError
		self.frappe.get_roles = Mock(return_value=["Installation Manager"])
		self.frappe.db = Mock()
		self.frappe.db.get_value.return_value = "01012345678"
		self.note = Record(
			name="INS-001",
			docstatus=0,
			order_type="معاينة",
			custom_insptype="بوابات",
			customer="CUST-001",
			customer_name="Customer",
			company="Company",
			customer_address="ADDR-001",
			address_display="Site address",
			check_permission=Mock(),
		)
		self.frappe.get_doc = Mock(return_value=self.note)

		def throw(message, exception=ValueError):
			raise exception(message)

		self.frappe.throw = throw
		with patch.dict(sys.modules, {"frappe": self.frappe}):
			spec = importlib.util.spec_from_file_location("_inspection_test", APP / "inspection.py")
			self.module = importlib.util.module_from_spec(spec)
			spec.loader.exec_module(self.module)

	def report(self, **kwargs):
		return Record(installation_note="INS-001", get_doc_before_save=lambda: None, **kwargs)

	def test_report_type_matrix(self):
		for order_type in ("معاينة", "تركيبات", "صيانة", "", None, "unknown"):
			self.note["order_type"] = order_type
			for report_type in ("Inspection Report", "Installation Report"):
				with self.subTest(order_type=order_type, report_type=report_type):
					allowed = (
						order_type == "معاينة"
						if report_type == "Inspection Report"
						else order_type in ("تركيبات", "صيانة")
					)
					if allowed:
						self.assertIs(self.module.get_source("INS-001", report_type), self.note)
					else:
						with self.assertRaises(ValueError):
							self.module.get_source("INS-001", report_type)
		self.note.check_permission.assert_called_with("read")

	def test_source_permission_is_enforced(self):
		self.note["check_permission"] = Mock(side_effect=PermissionError)
		with self.assertRaises(PermissionError):
			self.module.get_inspection_details("INS-001")

	def test_missing_cancelled_and_invalid_sources_are_rejected(self):
		with self.assertRaises(ValueError):
			self.module.get_source(None, "Inspection Report")
		self.note["docstatus"] = 2
		with self.assertRaises(ValueError):
			self.module.get_source("INS-001", "Inspection Report")
		self.note["docstatus"] = 0
		for value in (None, "", "unsupported"):
			self.note["custom_insptype"] = value
			with self.assertRaises(ValueError):
				self.module.get_source("INS-001", "Inspection Report")

	def test_fetched_fields_override_client_values(self):
		doc = self.report(customer="forged", inspection_type="شاتر", mobile="wrong")
		self.module.validate_inspection_report(doc)
		self.assertEqual(doc["customer"], "CUST-001")
		self.assertEqual(doc["inspection_type"], "بوابات")
		self.assertEqual(doc["mobile"], "01012345678")
		self.assertEqual(doc["address_display"], "Site address")
		self.frappe.db.get_value.assert_called_with("Customer", "CUST-001", "رقم_الموبيل")

	def test_mapped_inspection_report_contains_source_and_details(self):
		report = Record(check_permission=Mock())
		self.frappe.new_doc = Mock(return_value=report)
		result = self.module.make_inspection_report("INS-001")
		self.assertIs(result, report)
		self.assertEqual(result["installation_note"], "INS-001")
		self.assertEqual(result["inspection_type"], "بوابات")
		self.assertEqual(result["customer"], "CUST-001")
		self.assertEqual(result["mobile"], "01012345678")
		report.check_permission.assert_called_once_with("create")

	def test_creation_and_source_details_fetch_unique_note_technicians(self):
		self.note["installation_team_table"] = [
			Record(employee="EMP-1", employee_name="Technician One"),
			Record(employee="EMP-1", employee_name="Duplicate"),
			Record(employee="EMP-2", employee_name="Technician Two"),
			Record(employee=None),
		]
		expected = [
			{"employee": "EMP-1", "employee_name": "Technician One"},
			{"employee": "EMP-2", "employee_name": "Technician Two"},
		]
		self.assertEqual(self.module.get_inspection_details("INS-001")["technicians"], expected)
		report = Record(check_permission=Mock())
		self.frappe.new_doc = Mock(return_value=report)
		self.assertEqual(self.module.make_inspection_report("INS-001")["technicians"], expected)
		doc = self.report()
		self.module.validate_inspection_report(doc)
		self.assertEqual(doc["technicians"], expected)

	def test_refetch_does_not_replace_reviewed_team_or_signatures(self):
		self.note["installation_team_table"] = [Record(employee="EMP-1")]
		doc = self.report(technicians=[Record(employee="EMP-2", signature="saved-signature")])
		self.module.validate_inspection_report(doc)
		self.assertEqual(doc["technicians"][0]["employee"], "EMP-2")
		self.assertEqual(doc["technicians"][0]["signature"], "saved-signature")

	def test_every_inspection_table_matches_its_type(self):
		for table, allowed_type in self.module.TABLE_TYPES.items():
			for inspection_type in self.module.INSPECTION_TYPES:
				with self.subTest(table=table, inspection_type=inspection_type):
					self.note["custom_insptype"] = inspection_type
					doc = self.report(**{table: [Record(qty=1)]})
					if inspection_type == allowed_type:
						self.module.validate_inspection_report(doc)
					else:
						with self.assertRaises(ValueError):
							self.module.validate_inspection_report(doc)

	def test_existing_inspection_type_and_source_cannot_be_replaced(self):
		for previous in (
			Record(installation_note="INS-001", inspection_type="شاتر"),
			Record(installation_note="INS-002", inspection_type="بوابات"),
		):
			doc = self.report()
			doc["get_doc_before_save"] = lambda: previous
			with self.assertRaises(ValueError):
				self.module.validate_inspection_report(doc)

	def test_negative_quantities_dimensions_and_incentives_are_rejected(self):
		for table, row in (
			("gate_items", Record(qty=-1)),
			("gate_items", Record(length=-1)),
			("gate_items", Record(width=-1)),
			("technicians", Record(incentive=-1)),
		):
			with self.subTest(table=table, row=row), self.assertRaises(ValueError):
				self.module.validate_inspection_report(self.report(**{table: [row]}))
		self.note["custom_insptype"] = "انظمة مراقبة"
		with self.assertRaises(ValueError):
			self.module.validate_inspection_report(self.report(recorder_qty=-1))

	def test_installation_report_hook_checks_order_type(self):
		with self.assertRaises(ValueError):
			self.module.validate_installation_report(self.report())
		for order_type in ("تركيبات", "صيانة"):
			self.note["order_type"] = order_type
			self.module.validate_installation_report(self.report())

	def test_camera_header_details_require_camera_inspection(self):
		for field, value in (
			("recorder_type", "DVR"),
			("recorder_qty", 1),
			("network_provider", "من خلال العميل"),
		):
			with self.subTest(field=field), self.assertRaises(ValueError):
				self.module.validate_inspection_report(self.report(**{field: value}))

	def test_manager_orders_inspection_then_submits_only_after_finished(self):
		doc = self.report(status="Ordered")
		self.module.validate_inspection_status(doc)
		self.assertEqual(doc["status"], "Ordered")
		with self.assertRaises(ValueError):
			self.module.submit_inspection_report(doc)
		doc["status"] = "Finished"
		self.module.submit_inspection_report(doc)
		self.assertEqual(doc["status"], "Submitted")

	def test_order_action_persists_status_and_rejects_other_roles(self):
		report = self.report(name="INSP-1", status="Draft", docstatus=0, save=Mock(), check_permission=Mock())
		self.frappe.get_doc.return_value = report
		self.assertEqual(self.module.order_inspection_report("INSP-1"), "INSP-1")
		self.assertEqual(report["status"], "Ordered")
		report.save.assert_called_once()
		report.check_permission.assert_called_with("write")
		self.module.order_inspection_report("INSP-1")
		report.save.assert_called_once()
		self.frappe.get_roles.return_value = ["Installation User"]
		with self.assertRaises(PermissionError):
			self.module.order_inspection_report("INSP-1")

	def test_technicians_cannot_order_change_status_or_submit(self):
		self.frappe.get_roles.return_value = ["Installation User"]
		with self.assertRaises(PermissionError):
			self.module.validate_inspection_status(self.report(status="Ordered"))
		with self.assertRaises(PermissionError):
			self.module.submit_inspection_report(self.report(status="Finished"))
		self.module.validate_inspection_status(self.report(status="Draft"))

	def test_inspection_cannot_skip_order_or_fake_submission(self):
		for status in ("In Progress", "Finished", "Submitted"):
			with self.subTest(status=status), self.assertRaises(ValueError):
				self.module.validate_inspection_status(self.report(status=status))

	def test_existing_arabic_inspection_status_is_preserved_as_equivalent(self):
		doc = self.report(status="مكتملة")
		doc["get_doc_before_save"] = lambda: Record(status="مكتملة", docstatus=0)
		self.module.validate_inspection_status(doc)
		self.assertEqual(doc["status"], "Finished")


class TestInspectionConfiguration(unittest.TestCase):
	def test_only_installation_manager_has_submit_permission(self):
		docs = json.loads((APP / "fixtures/01_doctype.json").read_text(encoding="utf-8"))
		report = next(doc for doc in docs if doc["name"] == "Inspection Report")
		self.assertTrue(report["is_submittable"])
		for permission in report["permissions"]:
			self.assertEqual(bool(permission.get("submit")), permission["role"] == "Installation Manager")

	def test_report_tables_and_visibility_follow_the_templates(self):
		docs = json.loads((APP / "fixtures" / "01_doctype.json").read_text(encoding="utf-8"))
		by_name = {doc["name"]: doc for doc in docs}
		report = by_name["Inspection Report"]
		fields = {field["fieldname"]: field for field in report["fields"]}
		for table, expected in {
			"gate_items": "بوابات",
			"shutter_items": "شاتر",
			"camera_items": "انظمة مراقبة",
			"cable_items": "انظمة مراقبة",
			"accessory_items": "انظمة مراقبة",
			"general_items": "اخري",
		}.items():
			self.assertEqual(fields[table]["depends_on"], f"eval:doc.inspection_type == '{expected}'")
			child = by_name[fields[table]["options"]]
			self.assertTrue(child["istable"])
			self.assertEqual(child["editable_grid"], 0)
			self.assertLessEqual(sum(field.get("columns", 0) for field in child["fields"]), 10)
		self.assertEqual(fields["inspection_type"]["read_only"], 1)
		self.assertTrue(fields["installation_note"]["reqd"])
		self.assertEqual(fields["manager_signature"]["fieldtype"], "Signature")
		self.assertEqual(fields["customer_signature"]["fieldtype"], "Signature")
		technician = next(p for p in report["permissions"] if p["role"] == "Installation User")
		self.assertTrue(technician["create"])
		self.assertTrue(technician["if_owner"])


if __name__ == "__main__":
	unittest.main()
