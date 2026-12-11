"""Provide Installation Note connections independently of saved custom links."""


def get_data(data):
	transactions = data.setdefault("transactions", [])
	fieldnames = data.setdefault("non_standard_fieldnames", {})
	if transactions is None:
		transactions = data["transactions"] = []
	if fieldnames is None:
		fieldnames = data["non_standard_fieldnames"] = {}
	connected = {item for group in transactions for item in group.get("items", [])}
	missing = []
	for doctype in ("Inspection Report", "Project Attendance"):
		fieldnames[doctype] = "installation_note"
		if doctype not in connected:
			missing.append(doctype)
	if missing:
		transactions.append({"label": "Reports", "items": missing})
	return data
