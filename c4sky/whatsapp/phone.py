"""Normalize individual mobile numbers without accepting WhatsApp groups or LIDs."""

import re


def normalize_mobile(value, country_code="20"):
	if not isinstance(value, str):
		raise ValueError("Invalid mobile number")
	value = value.strip().translate(str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789"))
	if value.endswith("@c.us"):
		value = value[:-5]
	value = re.sub(r"[\s()\-]", "", value)
	if not re.fullmatch(r"\+?[0-9]+", value):
		raise ValueError("Invalid mobile number")
	if value.startswith("+"):
		value = value[1:]
	elif value.startswith("00"):
		value = value[2:]
	elif value.startswith("0"):
		value = country_code + value[1:]
	elif not value.startswith(country_code) and len(value) <= 10:
		value = country_code + value
	if not re.fullmatch(r"[1-9][0-9]{7,14}", value):
		raise ValueError("Invalid mobile number")
	if value.startswith("20") and not re.fullmatch(r"201[0125][0-9]{8}", value):
		raise ValueError("Invalid Egyptian mobile number")
	return value
