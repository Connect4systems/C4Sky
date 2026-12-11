"""Configuration integrity tests runnable without a database or production access."""

import ast
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / "c4sky"


class TestInstallationConfiguration(unittest.TestCase):
	@classmethod
	def setUpClass(cls):
		cls.manifest = json.loads(
			(ROOT / "INSTALLATION_CONFIGURATION_MANIFEST.json").read_text(encoding="utf-8")
		)
		cls.files = cls.manifest["fixture_files_in_dependency_order"]
		cls.docs = []
		for filename in cls.files:
			cls.docs.extend(json.loads((APP / "fixtures" / filename).read_text(encoding="utf-8")))
		cls.by_key = {(doc["doctype"], doc["name"]): doc for doc in cls.docs}

	def test_fixture_inventory_is_complete_and_unique(self):
		expected = {(row["doctype"], row["name"]) for row in self.manifest["records"]}
		self.assertEqual(set(self.by_key), expected)
		self.assertEqual(len(self.docs), len(self.by_key))
		self.assertEqual(self.files, sorted(self.files))
		self.assertEqual(set(path.name for path in (APP / "fixtures").glob("*.json")), set(self.files))

	def test_production_states_are_preserved(self):
		for record in self.manifest["records"]:
			doc = self.by_key[record["doctype"], record["name"]]
			for flag in ("enabled", "disabled", "is_active"):
				if record[flag] is not None:
					self.assertEqual(doc.get(flag), record[flag], (doc["name"], flag))

	def test_custom_types_belong_to_c4sky_and_children_come_first(self):
		types = [doc for doc in self.docs if doc["doctype"] == "DocType"]
		names = [doc["name"] for doc in types]
		for name in (
			"Installation Report",
			"Customer Satisfaction Report",
		):
			doc = self.by_key["DocType", name]
			self.assertEqual(doc["module"], "C4Sky")
			self.assertEqual(doc["custom"], 1)
		for doc in types:
			for field in doc["fields"]:
				if field["fieldtype"] in ("Table", "Table MultiSelect") and field.get("options") in names:
					self.assertLess(names.index(field["options"]), names.index(doc["name"]))

	def test_form_route_and_guest_behavior_are_preserved(self):
		form = self.by_key["Web Form", "customer-satisfaction"]
		self.assertEqual(form["route"], "customer-satisfaction")
		self.assertEqual(form["doc_type"], "Customer Satisfaction Report")
		self.assertEqual(form["published"], 1)
		self.assertEqual(form["login_required"], 0)
		fields = {row["fieldname"] for row in form["web_form_fields"]}
		self.assertTrue({"installation_note", "client_company_name", "defects", "comments"} <= fields)

	def test_production_only_fields_and_links_are_included(self):
		for name in (
			"Installation Note-order_type",
			"Employee Checkin-installation_note",
			"Timesheet-installation_note",
			"Attendance Request-installation_note",
		):
			self.assertIn(("Custom Field", name), self.by_key)
		self.assertIn(("Print Format", "Install"), self.by_key)
		self.assertIn(("Client Script", "installation Note 2024"), self.by_key)

	def test_inspection_items_are_conditionally_required(self):
		optional = self.by_key["Property Setter", "Installation Note-items-reqd"]
		conditional = self.by_key["Property Setter", "Installation Note-items-mandatory_depends_on"]
		self.assertEqual(optional["value"], "0")
		self.assertEqual(conditional["value"], "eval:doc.order_type != 'معاينة'")

	def test_only_configuration_is_packaged(self):
		allowed = {
			"Role",
			"DocType",
			"Custom Field",
			"Property Setter",
			"Custom DocPerm",
			"Workflow State",
			"Workflow Action Master",
			"Workflow",
			"Client Script",
			"Server Script",
			"Print Format",
			"Notification",
			"Web Form",
			"Report",
			"Dashboard Chart Source",
			"Dashboard Chart",
			"Number Card",
			"Dashboard",
			"Workspace",
		}
		self.assertLessEqual({doc["doctype"] for doc in self.docs}, allowed)
		# The standard ERPNext DocType must not be copied or replaced.
		self.assertNotIn(("DocType", "Installation Note"), self.by_key)
		self.assertNotIn(("DocType", "Installation Note Item"), self.by_key)

	def test_python_sources_parse(self):
		for path in APP.rglob("*.py"):
			ast.parse(path.read_text(encoding="utf-8"), filename=str(path))


if __name__ == "__main__":
	unittest.main()
