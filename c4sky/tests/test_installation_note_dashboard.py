"""Regression checks for Connections when saved custom links are incomplete."""

import unittest

from c4sky.overrides.installation_note_dashboard import get_data


class TestInstallationNoteDashboard(unittest.TestCase):
	def test_adds_inspection_preserving_existing_connections_and_link_fields(self):
		data = {
			"fieldname": "custom_reference",
			"transactions": [{"label": None, "items": ["Web Form", "Installation Report", "Project Attendance"]}],
			"non_standard_fieldnames": {"Web Form": "custom_reference"},
		}
		result = get_data(data)
		get_data(result)
		items = [item for group in result["transactions"] for item in group["items"]]
		self.assertEqual(items.count("Inspection Report"), 1)
		self.assertEqual(items.count("Project Attendance"), 1)
		self.assertIn("Installation Report", items)
		self.assertEqual(result["non_standard_fieldnames"]["Inspection Report"], "installation_note")
		self.assertEqual(result["non_standard_fieldnames"]["Project Attendance"], "installation_note")
		self.assertEqual(result["non_standard_fieldnames"]["Web Form"], "custom_reference")

	def test_initializes_missing_or_null_dashboard_groups(self):
		for data in ({}, {"transactions": None, "non_standard_fieldnames": None}):
			with self.subTest(data=data):
				result = get_data(data)
				self.assertEqual(result["transactions"][0]["items"], ["Inspection Report", "Project Attendance"])
