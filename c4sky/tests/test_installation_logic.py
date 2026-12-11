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


class ItemRow(Record):
	__setattr__ = dict.__setitem__


class InstallationDocument(ItemRow):
	def append(self, field, values):
		row = ItemRow(values)
		self.setdefault(field, []).append(row)
		return row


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
		utils.flt = lambda value: float(value or 0)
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

	def item_module(self):
		self.frappe.get_cached_doc = Mock(
			side_effect=lambda doctype, code: Record(
				item_name=code + " service",
				description=code + " description",
				disabled=0,
				check_permission=Mock(),
			)
		)
		return self.load("installation")

	def test_order_type_defaults_are_inserted_and_not_duplicated(self):
		module = self.item_module()
		for order_type, code in (("صيانة", "Maint1"), ("تركيبات", "S1")):
			with self.subTest(order_type=order_type):
				doc = InstallationDocument(order_type=order_type, items=[])
				module.prepare_order_type_items(doc)
				module.prepare_order_type_items(doc)
				self.assertEqual(len(doc["items"]), 1)
				self.assertEqual(doc["items"][0]["item_code"], code)
				self.assertEqual(doc["items"][0]["item_name"], code + " service")
				self.assertEqual(doc["items"][0]["qty"], 1)
				self.assertEqual(doc["total_qty"], 1)
				self.assertEqual(doc["total_amount"], 0)

	def test_switching_order_type_reuses_service_row(self):
		module = self.item_module()
		doc = InstallationDocument(order_type="صيانة", items=[])
		module.prepare_order_type_items(doc)
		doc["items"][0].update(qty=2, rate=50)
		doc["order_type"] = "تركيبات"
		module.prepare_order_type_items(doc)
		self.assertEqual(len(doc["items"]), 1)
		self.assertEqual(doc["items"][0]["item_code"], "S1")
		self.assertEqual(doc["total_amount"], 100)

	def test_default_service_preserves_other_and_source_linked_items(self):
		module = self.item_module()
		for existing in (
			ItemRow(item_code="OTHER", qty=2, rate=10),
			ItemRow(item_code="S1", qty=2, rate=10, sales_order_item="SO-ROW-1"),
			ItemRow(item_code="S1", qty=2, rate=10, prevdoc_detail_docname="DN-ROW-1"),
			ItemRow(item_code="S1", qty=2, rate=10, serial_no="SERIAL-1"),
		):
			with self.subTest(existing=existing):
				doc = InstallationDocument(order_type="صيانة", items=[existing.copy()])
				doc["items"] = [ItemRow(row) for row in doc["items"]]
				module.prepare_order_type_items(doc)
				self.assertEqual(doc["items"][0]["item_code"], existing["item_code"])
				self.assertEqual(doc["items"][1]["item_code"], "Maint1")
				self.assertEqual(doc["total_qty"], 3)
				self.assertEqual(doc["total_amount"], 20)

	def test_inspection_does_not_add_items(self):
		module = self.item_module()
		doc = InstallationDocument(order_type="معاينة", items=[])
		module.prepare_order_type_items(doc)
		self.assertEqual(doc["items"], [])
		self.assertEqual(doc["total_qty"], 0)
		self.frappe.get_cached_doc.assert_not_called()

	def test_disabled_service_item_is_rejected(self):
		module = self.item_module()
		self.frappe.get_cached_doc.side_effect = None
		self.frappe.get_cached_doc.return_value = Record(disabled=1)
		with self.assertRaises(ValueError):
			module.prepare_order_type_items(InstallationDocument(order_type="صيانة", items=[]))

	def test_inspection_override_skips_only_the_empty_table_check(self):
		class BaseInstallationNote(dict):
			def check_item_table(self):
				if not self.get("items"):
					raise ValueError("Items required")

			def validate(self):
				self.check_item_table()
				self["other_validation_ran"] = True

		base = types.ModuleType("erpnext.selling.doctype.installation_note.installation_note")
		base.InstallationNote = BaseInstallationNote
		with patch.dict(sys.modules, {base.__name__: base}):
			spec = importlib.util.spec_from_file_location(
				"_note_override", APP / "overrides" / "installation_note.py"
			)
			module = importlib.util.module_from_spec(spec)
			spec.loader.exec_module(module)
		for order_type in ("معاينة", "صيانة", "تركيبات", None):
			doc = module.C4SkyInstallationNote(order_type=order_type, items=[])
			if order_type == "معاينة":
				doc.validate()
				self.assertTrue(doc["other_validation_ran"])
			else:
				with self.assertRaises(ValueError):
					doc.validate()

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
