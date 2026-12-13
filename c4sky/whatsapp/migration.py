"""Seed approved numbers and Test Mode without enabling any sending feature."""

import frappe


def execute():
	marker = "c4sky.whatsapp.setup_test_mode_v1"
	if frappe.db.exists("Patch Log", {"patch": marker}):
		return
	defaults = {"test_mode": 1, "test_mobile_number": "01119997599", "notification_mobile_number": "01006676145"}
	for field, value in defaults.items():
		rows = frappe.db.sql("select value from `tabSingles` where doctype=%s and field=%s",
			("WhatsApp Settings", field))
		if not rows or (field != "test_mode" and not rows[0][0]):
			frappe.db.set_single_value("WhatsApp Settings", field, value)
	frappe.get_doc({"doctype": "Patch Log", "patch": marker}).insert(ignore_permissions=True)


def initialize_media():
	from c4sky.whatsapp.media import DEFAULT_HOSTS

	marker = "c4sky.whatsapp.media_settings_v1"
	if frappe.db.exists("Patch Log", {"patch": marker}):
		return
	for field, value in {"media_max_mb": 20, "media_download_hosts": DEFAULT_HOSTS}.items():
		rows = frappe.db.sql("select value from `tabSingles` where doctype=%s and field=%s", ("WhatsApp Settings", field))
		if not rows or not rows[0][0]:
			frappe.db.set_single_value("WhatsApp Settings", field, value)
	frappe.get_doc({"doctype": "Patch Log", "patch": marker}).insert(ignore_permissions=True)
