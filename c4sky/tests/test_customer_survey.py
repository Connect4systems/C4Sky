"""Security and transaction-boundary tests for private installation surveys."""

import hashlib
import importlib.util
import json
import sys
import types
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import Mock, patch

APP = Path(__file__).resolve().parents[1]
NOW = datetime(2026, 12, 13, 12)
TOKEN = "a" * 43


class Record(dict):
	def __getattr__(self, key):
		return self.get(key)

	def __setattr__(self, key, value):
		self[key] = value


class TestCustomerSurvey(unittest.TestCase):
	def setUp(self):
		self.frappe = types.ModuleType("frappe")
		self.frappe._ = lambda text: text
		self.frappe.whitelist = lambda **kwargs: lambda fn: fn
		self.frappe.PermissionError = PermissionError
		self.frappe.get_roles = Mock(return_value=["Installation Manager"])
		self.frappe.has_permission = Mock(return_value=False)
		self.frappe.session = Record(user="Guest")
		self.frappe.parse_json = json.loads
		self.frappe.db = Mock()
		self.frappe.db.get_single_value.return_value = 14
		self.frappe.db.get_value.return_value = "NOTE-1"
		self.frappe.db.get_value.side_effect = lambda doctype, *args, **kwargs: (
			self.note if doctype == "Installation Note" else self.frappe.db.get_value.return_value
		)
		self.frappe.get_doc = Mock()
		self.frappe.new_doc = Mock()
		self.note = Record(
			name="NOTE-1", customer="CUST-1", customer_name="Customer", mobile="01012345678",
			docstatus=1, check_permission=Mock(),
		)
		self.invitation = Record(
			name="INV-1", customer="CUST-1", installation_note="NOTE-1", response=None,
			expires_at=NOW + timedelta(days=14), token_hash=hashlib.sha256(TOKEN.encode()).hexdigest(),
			encrypted_token="encrypted:" + TOKEN, save=Mock(),
		)
		self.report = Record(name="CSR-1", insert=Mock())
		utils = types.ModuleType("frappe.utils")
		utils.now_datetime = lambda: NOW
		utils.today = lambda: "2026-12-13"
		utils.get_datetime = lambda value: datetime.fromisoformat(value) if isinstance(value, str) else value
		utils.add_days = lambda value, days: value + timedelta(days=days)
		utils.get_url = lambda path: "https://erp.example" + path
		limiter = types.ModuleType("frappe.rate_limiter")
		limiter.rate_limit = lambda **kwargs: lambda fn: fn
		password = types.ModuleType("frappe.utils.password")
		password.encrypt = lambda text: "encrypted:" + text
		password.decrypt = lambda text: text.removeprefix("encrypted:")

		def throw(message, exception=ValueError):
			raise exception(message)

		self.frappe.throw = throw
		self.patcher = patch.dict(sys.modules, {
			"frappe": self.frappe, "frappe.utils": utils, "frappe.rate_limiter": limiter,
			"frappe.utils.password": password,
		})
		self.patcher.start()
		self.addCleanup(self.patcher.stop)
		spec = importlib.util.spec_from_file_location("_customer_survey_test", APP / "customer_survey.py")
		self.module = importlib.util.module_from_spec(spec)
		spec.loader.exec_module(self.module)

		def get_doc(*args):
			if isinstance(args[0], dict):
				return self.invitation
			if args[0] == "Installation Note":
				return self.note
			if args[0] == self.module.REPORT:
				return self.report
			return self.invitation

		self.frappe.get_doc.side_effect = get_doc
		self.frappe.new_doc.return_value = self.report
		self.frappe.db.sql.side_effect = lambda query, *args, **kwargs: (
			[self.note] if "tabInstallation Note" in query else [self.invitation]
		)

	def answers(self, **overrides):
		return {
			**{field: 5 for field in self.module.RATINGS},
			"defects": self.module.DEFECTS[-1], "select_1": "Yes", **overrides,
		}

	def test_only_manager_with_note_permission_can_generate_or_read_result(self):
		self.frappe.get_roles.return_value = ["Installation User"]
		for action in (self.module.create_invitation, self.module.get_result):
			with self.assertRaises(PermissionError):
				action("NOTE-1")
		self.frappe.db.sql.assert_not_called()
		self.frappe.get_roles.return_value = ["Installation Manager"]
		self.note.check_permission.side_effect = PermissionError
		with self.assertRaises(PermissionError):
			self.module.create_invitation("NOTE-1")

	def test_reuses_active_link_without_sending_or_changing_expiry(self):
		result = self.module.create_invitation("NOTE-1")
		self.assertEqual(result["url"], "https://erp.example/customer-feedback#token=" + TOKEN)
		self.invitation.save.assert_not_called()
		self.note.check_permission.assert_called_once_with("read")

	def test_first_invitation_stores_only_hash_and_encrypted_secret(self):
		self.frappe.db.sql.side_effect = lambda query, *args, **kwargs: (
			[self.note] if "tabInstallation Note" in query else []
		)
		self.frappe.new_doc.return_value = self.invitation
		with patch.object(self.module.secrets, "token_urlsafe", return_value=TOKEN):
			result = self.module.create_invitation("NOTE-1")
		self.assertTrue(result["url"].endswith(TOKEN))
		self.assertEqual(self.invitation.encrypted_token, "encrypted:" + TOKEN)
		self.assertEqual(self.invitation.token_hash, hashlib.sha256(TOKEN.encode()).hexdigest())
		self.invitation.save.assert_called_once_with(ignore_permissions=True)
		self.frappe.new_doc.assert_called_once_with(self.module.INVITATION)

	def test_expired_link_rotates_secret_and_hash(self):
		self.invitation.expires_at = NOW - timedelta(seconds=1)
		with patch.object(self.module.secrets, "token_urlsafe", return_value="b" * 43):
			result = self.module.create_invitation("NOTE-1")
		self.assertTrue(result["url"].endswith("b" * 43))
		self.assertEqual(self.invitation.token_hash, hashlib.sha256(("b" * 43).encode()).hexdigest())
		self.assertEqual(self.invitation.expires_at, NOW + timedelta(days=14))
		self.invitation.save.assert_called_once_with(ignore_permissions=True)

	def test_completed_invitation_never_rotates_or_creates_new_response(self):
		self.invitation.response = "CSR-1"
		self.assertEqual(self.module.create_invitation("NOTE-1"), {"status": "completed"})
		self.invitation.save.assert_not_called()

	def test_draft_and_cancelled_notes_cannot_generate_invitation(self):
		for status in (0, 2):
			self.note.docstatus = status
			with self.assertRaises(ValueError):
				self.module.create_invitation("NOTE-1")
		self.invitation.save.assert_not_called()

	def test_invalid_token_is_rejected_before_any_database_lookup(self):
		for value in (None, "", "4026", "../" + TOKEN, TOKEN + "a"):
			with self.subTest(value=value), self.assertRaises(ValueError):
				self.module.get_survey(value)
		self.frappe.db.get_value.assert_not_called()

	def test_unknown_and_revoked_tokens_cannot_submit(self):
		self.frappe.db.get_value.return_value = None
		with self.assertRaises(ValueError):
			self.module.submit_survey(TOKEN, self.answers())
		self.report.insert.assert_not_called()

	def test_preview_does_not_expose_phone_secret_or_previous_answers(self):
		result = self.module.get_survey(TOKEN)
		self.assertEqual(result["installation_note"], "NOTE-1")
		self.assertNotIn("mobile", result)
		self.assertNotIn(TOKEN, json.dumps(result))
		self.assertNotIn("answers", result)

	def test_expired_and_completed_links_return_only_status(self):
		self.invitation.expires_at = NOW
		for action, args in ((self.module.get_survey, (TOKEN,)),
							(self.module.submit_survey, (TOKEN, self.answers()))):
			self.assertEqual(action(*args), {"status": "expired"})
		self.invitation.response = "CSR-1"
		self.assertEqual(self.module.get_survey(TOKEN), {"status": "completed"})
		self.assertEqual(self.module.submit_survey(TOKEN, self.answers()), {"status": "completed"})
		self.report.insert.assert_not_called()

	def test_cancelled_note_or_changed_customer_invalidates_link(self):
		for key, value in (("docstatus", 2), ("customer", "CUST-OTHER")):
			original = self.note[key]
			self.note[key] = value
			with self.assertRaises(ValueError):
				self.module.submit_survey(TOKEN, self.answers())
			self.note[key] = original
		self.report.insert.assert_not_called()

	def test_forged_customer_note_owner_and_flags_are_rejected(self):
		for field in ("client_company_name", "installation_note", "owner", "flags", "phone_number", "date"):
			with self.subTest(field=field), self.assertRaises(ValueError):
				self.module.validate_answers(self.answers(**{field: "forged"}))

	def test_invalid_ratings_choices_and_text_are_rejected(self):
		for value in (None, True, 0, 6, 1.5, "5", float("nan")):
			with self.subTest(value=value), self.assertRaises(ValueError):
				self.module.validate_answers(self.answers(overall_performance=value))
		for override in ({"defects": "Other"}, {"select_1": "Maybe"},
						{"comments": "x" * 2001}, {"department": []}):
			with self.subTest(override=override), self.assertRaises(ValueError):
				self.module.validate_answers(self.answers(**override))

	def test_valid_submission_uses_source_and_locks_before_writes(self):
		result = self.module.submit_survey(TOKEN, json.dumps(self.answers(comments="Good")))
		self.assertEqual(result, {"status": "completed"})
		self.assertEqual(self.report.client_company_name, "CUST-1")
		self.assertEqual(self.report.installation_note, "NOTE-1")
		self.assertEqual(self.report.phone_number, "01012345678")
		self.assertEqual(self.report.overall_performance, 1)
		self.assertEqual(self.invitation.response, "CSR-1")
		self.report.insert.assert_called_once_with(ignore_permissions=True)
		self.invitation.save.assert_called_once_with(ignore_permissions=True)
		queries = [call.args[0] for call in self.frappe.db.sql.call_args_list]
		self.assertIn("tabInstallation Note", queries[0])
		self.assertTrue(all("for update" in query for query in queries))
		self.frappe.db.commit.assert_not_called()
		self.assertIsNone(self.module._verified_source.get())
		# Simulate another POST after the first transaction has committed.
		self.module.submit_survey(TOKEN, self.answers())
		self.assertEqual(self.report.insert.call_count, 1)

	def test_failed_insert_restores_context_and_does_not_mark_complete(self):
		self.report.insert.side_effect = RuntimeError("database error")
		with self.assertRaises(RuntimeError):
			self.module.submit_survey(TOKEN, self.answers())
		self.assertIsNone(self.module._verified_source.get())
		self.assertIsNone(self.invitation.response)
		self.invitation.save.assert_not_called()
		self.frappe.db.commit.assert_not_called()

	def test_legacy_guest_form_cannot_bypass_token_check_using_doc_flags(self):
		self.report.flags = Record(ignore_permissions=True, verified=True)
		with self.assertRaises(PermissionError):
			self.module.protect_report_insert(self.report)
		self.frappe.session.user = "website@example.com"
		with self.assertRaises(PermissionError):
			self.module.protect_report_insert(self.report)

	def test_verified_insert_binds_source_on_server(self):
		context = self.module._verified_source.set(self.note)
		try:
			self.module.protect_report_insert(self.report)
		finally:
			self.module._verified_source.reset(context)
		self.assertEqual(self.report.installation_note, "NOTE-1")
		self.assertEqual(self.report.client_company_name, "CUST-1")

	def test_result_returns_only_answers_after_note_permission_check(self):
		self.frappe.db.get_value.return_value = "CSR-1"
		self.report.update(self.answers())
		self.report.installation_note = "NOTE-1"
		self.report.overall_performance = 0.8
		self.report.date = "2026-12-13"
		result = self.module.get_result("NOTE-1")
		self.note.check_permission.assert_called_once_with("read")
		self.assertEqual(result["ratings"][3]["value"], 4)
		self.assertNotIn("phone_number", result["answers"])
		self.report.installation_note = "NOTE-OTHER"
		with self.assertRaises(PermissionError):
			self.module.get_result("NOTE-1")

	def test_schema_has_unique_note_and_no_guest_access(self):
		path = APP / "c4sky/doctype/customer_survey_invitation/customer_survey_invitation.json"
		schema = json.loads(path.read_text(encoding="utf-8"))
		fields = {field["fieldname"]: field for field in schema["fields"]}
		self.assertTrue(fields["installation_note"]["unique"])
		self.assertTrue(fields["token_hash"]["unique"])
		self.assertTrue(fields["encrypted_token"]["hidden"])
		self.assertTrue(fields["encrypted_token"]["read_only"])
		self.assertEqual(schema["permissions"], [{"role": "System Manager", "read": 1}])


if __name__ == "__main__":
	unittest.main()
