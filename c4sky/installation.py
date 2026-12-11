"""Installation Note creation owned by C4Sky."""

import frappe
from frappe import _
from frappe.utils import flt, today

ORDER_TYPE_ITEMS = {"صيانة": "Maint1", "تركيبات": "S1"}
ITEM_REFERENCES = (
	"sales_order_item",
	"prevdoc_detail_docname",
	"prevdoc_docname",
	"serial_no",
	"serial_and_batch_bundle",
)


def order_type_item_details(order_type):
	code = ORDER_TYPE_ITEMS.get(order_type)
	if not code:
		return None
	item = frappe.get_cached_doc("Item", code)
	if item.get("disabled"):
		frappe.throw(_("The default Item {0} is disabled.").format(code))
	return {"item_code": code, "item_name": item.get("item_name"), "description": item.get("description")}


@frappe.whitelist()
def get_order_type_item(order_type):
	code = ORDER_TYPE_ITEMS.get(order_type)
	if code:
		frappe.get_cached_doc("Item", code).check_permission("read")
	return order_type_item_details(order_type)


def prepare_order_type_items(doc, method=None):
	"""Add/switch the service item without replacing source-linked or other item rows."""
	code = ORDER_TYPE_ITEMS.get(doc.get("order_type"))
	if code:
		rows = doc.get("items") or []
		if not any(row.get("item_code") == code for row in rows):
			details = order_type_item_details(doc.get("order_type"))
			row = next(
				(
					row
					for row in rows
					if (not row.get("item_code") or row.get("item_code") in ORDER_TYPE_ITEMS.values())
					and not any(row.get(field) for field in ITEM_REFERENCES)
				),
				None,
			)
			if row is None:
				row = doc.append("items", {"qty": 1, "rate": 0, "amount": 0})
			row.update(details)
			if not row.get("qty"):
				row.qty = 1
	for row in doc.get("items") or []:
		row.amount = flt(row.get("qty")) * flt(row.get("rate"))
	doc.total_qty = sum(flt(row.get("qty")) for row in doc.get("items") or [])
	doc.total_amount = sum(flt(row.get("amount")) for row in doc.get("items") or [])


def on_sales_order_submit(doc, method=None):
	if not doc.get("auto_create_installation_note_on_submit"):
		return
	return create_installation_note(doc, "Sales Order", today())


def create_installation_note(doc, source_doctype, installation_date):
	note = frappe.get_doc(
		{
			"doctype": "Installation Note",
			"sales_order" if source_doctype == "Sales Order" else "delivery_note": doc.name,
			"company": doc.get("company"),
			"customer": doc.customer,
			"customer_group": doc.get("customer_group"),
			"territory": doc.get("territory"),
			"customer_address": doc.get("customer_address"),
			"contact_person": doc.get("contact_person"),
			"inst_date": installation_date,
		}
	)
	total_qty = total_amount = 0
	for row in doc.items:
		item = {
			key: row.get(key)
			for key in ("idx", "item_code", "item_name", "description", "qty", "rate", "amount")
		}
		if source_doctype == "Delivery Note":
			item.update(
				prevdoc_detail_docname=row.name, prevdoc_docname=doc.name, prevdoc_doctype="Delivery Note"
			)
		else:
			# ERPNext validates these native references against Delivery Note tables,
			# even when prevdoc_doctype says Sales Order. Keep them empty for SOs.
			item["sales_order_item"] = row.name
		note.append("items", item)
		total_qty += row.get("qty") or 0
		total_amount += row.get("amount") or 0
	note.total_qty = total_qty
	note.total_amount = total_amount
	note.insert(ignore_permissions=True)
	frappe.msgprint(_("Installation Note {0} Created").format(note.name))
	return note


def create_from_delivery_note(doc, method=None):
	"""Legacy helper; intentionally not hooked (automatic creation was disabled)."""
	return create_installation_note(doc, "Delivery Note", doc.posting_date)
