"""Export only the configuration records owned by the installation package."""

import json
from pathlib import Path

import frappe


def export_configuration():
	"""Run using bench execute after reviewing configuration changes on a site."""
	from frappe.core.doctype.data_import.data_import import export_json

	root = Path(frappe.get_app_path("c4sky")).parent
	manifest = json.loads((root / "INSTALLATION_CONFIGURATION_MANIFEST.json").read_text(encoding="utf-8"))
	by_type = {}
	for row in manifest["records"]:
		by_type.setdefault(row["doctype"], []).append(row["name"])
	for filename in manifest["fixture_files_in_dependency_order"]:
		path = root / "c4sky" / "fixtures" / filename
		existing = json.loads(path.read_text(encoding="utf-8"))
		doctype = existing[0]["doctype"]
		export_json(doctype, str(path), filters={"name": ["in", by_type[doctype]]}, order_by="name asc")
		if doctype == "DocType":
			docs = json.loads(path.read_text(encoding="utf-8"))
			docs.sort(key=lambda doc: (not doc.get("istable"), doc["name"]))
			path.write_text(json.dumps(docs, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
