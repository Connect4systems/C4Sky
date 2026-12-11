"""Behavior checks with an isolated Frappe stub; no site access or external calls."""

import importlib.util
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

APP = Path(__file__).resolve().parents[1]


class Record(dict):
	def __getattr__(self, name):
		return self[name]


class TestInstallationLogic(unittest.TestCase):
	def setUp(self):
		self.frappe = types.ModuleType("frappe")
		self.frappe._ = lambda value: value
		self.frappe.whitelist = lambda **kwargs: lambda function: function
		self.frappe.PermissionError = PermissionError
		self.frappe.has_permission = Mock(return_value=True)
		self.frappe.conf = {"c4sky_opencage_api_key": "test-key"}
		self.frappe.get_doc = Mock()
		self.frappe.msgprint = Mock()

		def throw(message, exception=ValueError):
			raise exception(message)

		self.frappe.throw = throw
		utils = types.ModuleType("frappe.utils")
		utils.today = lambda: "2026-12-11"
		integration = types.ModuleType("frappe.integrations.utils")
		self.get_request = integration.make_get_request = Mock(return_value={"results": []})
		self.modules = patch.dict(
			sys.modules,
			{
				"frappe": self.frappe,
				"frappe.utils": utils,
				"frappe.integrations": types.ModuleType("frappe.integrations"),
				"frappe.integrations.utils": integration,
			},
		)
		self.modules.start()
		self.addCleanup(self.modules.stop)

	def load(self, name):
		spec = importlib.util.spec_from_file_location("_c4sky_test_" + name, APP / (name + ".py"))
		module = importlib.util.module_from_spec(spec)
		spec.loader.exec_module(module)
		return module

	def test_disabled_checkbox_creates_no_note(self):
		self.load("installation").on_sales_order_submit(Record(auto_create_installation_note_on_submit=0))
		self.frappe.get_doc.assert_not_called()

	def test_sales_order_items_reference_actual_source_rows(self):
		module = self.load("installation")
		note = Mock(name="Installation Note")
		note.name = "INS-001"
		self.frappe.get_doc.return_value = note
		doc = Record(name="SO-001", customer="Test Customer", auto_create_installation_note_on_submit=1)
		doc.items = [
			Record(
				name="SO-ITEM-1",
				idx=1,
				item_code="ITEM",
				item_name="Item",
				description="Item",
				qty=2,
				rate=5,
				amount=10,
			)
		]
		self.assertIs(module.on_sales_order_submit(doc), note)
		header = self.frappe.get_doc.call_args.args[0]
		self.assertEqual(header["sales_order"], "SO-001")
		self.assertNotIn("delivery_note", header)
		row = note.append.call_args.args[1]
		self.assertEqual(row["sales_order_item"], "SO-ITEM-1")
		for field in ("prevdoc_doctype", "prevdoc_docname", "prevdoc_detail_docname"):
			self.assertNotIn(field, row)
		self.assertEqual(row["amount"], 10)
		self.assertEqual(note.total_qty, 2)
		self.assertEqual(note.total_amount, 10)

	def test_delivery_note_helper_retains_native_delivery_references(self):
		module = self.load("installation")
		note = Mock()
		note.name = "INS-001"
		self.frappe.get_doc.return_value = note
		doc = Record(name="DN-001", customer="Test Customer", posting_date="2026-12-10")
		doc.items = [Record(name="DN-ITEM-1", qty=2, amount=10)]
		module.create_from_delivery_note(doc)
		row = note.append.call_args.args[1]
		self.assertEqual(row["prevdoc_docname"], "DN-001")
		self.assertEqual(row["prevdoc_detail_docname"], "DN-ITEM-1")
		self.assertEqual(row["prevdoc_doctype"], "Delivery Note")


if __name__ == "__main__":
	unittest.main()
