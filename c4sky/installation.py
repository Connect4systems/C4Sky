"""Installation Note creation owned by C4Sky."""

import frappe
from frappe import _
from frappe.utils import today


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
