from string import Formatter

import frappe
from frappe import _


def validate_template(template):
	try:
		fields = []
		for _literal, field, spec, conversion in Formatter().parse(template or ""):
			if field is not None:
				if field not in ("customer_name", "installation_note", "survey_link") or spec or conversion:
					raise ValueError
				fields.append(field)
		if "survey_link" not in fields:
			raise ValueError
	except ValueError:
		frappe.throw(_("The message must include {survey_link} and use only the documented placeholders."))
