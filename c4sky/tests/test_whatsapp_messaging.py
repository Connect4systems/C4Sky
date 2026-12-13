"""Automation safety, durable retries and authenticated webhook routing without real sends."""

import importlib.util
import json
import sys
import types
import unittest
from contextvars import ContextVar
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import Mock, patch

APP = Path(__file__).resolve().parents[1]
NOW = datetime(2026, 12, 13, 12)


class Record(dict):
	def __getattr__(self, name):
		return self.get(name)

	def __setattr__(self, name, value):
		self[name] = value


def load(name, path):
	spec = importlib.util.spec_from_file_location(name, path)
	module = importlib.util.module_from_spec(spec)
	spec.loader.exec_module(module)
	return module


class TestWhatsAppMessaging(unittest.TestCase):
	def setUp(self):
		self.frappe = types.ModuleType("frappe")
		self.frappe._ = lambda value: value
		self.frappe.PermissionError = PermissionError
		self.frappe.whitelist = lambda **kwargs: lambda fn: fn
		self.frappe.local = Record(site="erp.example")
		self.frappe.db = Mock()
		self.frappe.enqueue = Mock()
		self.frappe.logger = Mock()
		self.frappe.get_single = Mock()
		self.frappe.new_doc = Mock(side_effect=self.new_doc)
		self.frappe.get_doc = Mock(side_effect=self.get_doc)
		self.logs = {}
		self.after_commit = []
		self.frappe.db.after_commit.add.side_effect = self.after_commit.append
		self.frappe.db.exists.side_effect = lambda doctype, name: name in self.logs if isinstance(name, str) else False
		self.frappe.db.get_value.return_value = 1
		self.invitation_state = Record(customer="CUST-1", expires_at=NOW + timedelta(days=14), response=None)
		self.frappe.db.get_value.side_effect = lambda doctype, *args, **kwargs: (
			self.invitation_state if doctype == "Customer Survey Invitation" else 1
		)
		self.frappe.db.sql.side_effect = self.sql
		self.settings = Record(enabled=1, provider="WaPilot", connection_type="QR", instance_unique_name="instance4026",
			test_mode=1, test_mobile_number="01119997599", default_country_code="20",
			notification_mobile_number="01006676145", send_on_installation_submit=1,
			notify_survey_completion=1, forward_customer_replies=1, webhook_secret="private-webhook-key",
			message_template="عميلنا {customer_name}، تقييم {installation_note}: {survey_link}", save=Mock())
		self.settings.get_password = Mock(side_effect=lambda field, **kwargs: self.settings.get(field))
		self.frappe.get_single.return_value = self.settings
		self.note = Record(name="NOTE-1", customer="CUST-1", customer_name="Customer", mobile="01012345678", docstatus=1)
		self.report = Record(name="CSR-1", installation_note="NOTE-1", client_company_name="CUST-1", overall_performance=0.8)
		self.frappe.request = Record(args={"key": "private-webhook-key"}, content_length=100, get_json=Mock())
		self.frappe.request.get_data = Mock(side_effect=lambda **kwargs: json.dumps(
			self.frappe.request.get_json.return_value, ensure_ascii=False
		).encode("utf-8"))
		self.callbacks_provider = Mock()
		self.callbacks_provider.send_text.return_value = "provider-id-1"
		registry = types.ModuleType("c4sky.whatsapp")
		registry.get_provider = Mock(return_value=self.callbacks_provider)
		self.registry = registry
		utils = types.ModuleType("frappe.utils")
		utils.now_datetime = lambda: NOW
		utils.get_datetime = lambda value: datetime.fromisoformat(value) if isinstance(value, str) else value
		utils.get_url = lambda path: "https://erp.example" + path
		password = types.ModuleType("frappe.utils.password")
		password.encrypt = lambda value: "ENC:" + value
		password.decrypt = lambda value: value.removeprefix("ENC:")
		limiter = types.ModuleType("frappe.rate_limiter")
		limiter.rate_limit = lambda **kwargs: lambda fn: fn
		self.survey = types.ModuleType("c4sky.customer_survey")
		self.survey.issue_invitation = Mock(return_value={"status": "open", "invitation": "INV-1",
			"url": "https://erp.example/customer-feedback#token=secret"})
		self.survey._verified_source = ContextVar("test_verified_source", default=None)
		self.survey._require_manager = Mock(return_value=self.note)
		self.controller = types.ModuleType("c4sky.c4sky.doctype.whatsapp_settings.whatsapp_settings")
		self.controller.settings_for_manager = Mock(return_value=self.settings)

		def throw(message, exception=ValueError):
			raise exception(message)

		self.frappe.throw = throw
		self.patcher = patch.dict(sys.modules, {"frappe": self.frappe, "frappe.utils": utils,
			"frappe.utils.password": password, "frappe.rate_limiter": limiter, "c4sky.whatsapp": registry,
			"c4sky.customer_survey": self.survey,
			"c4sky.c4sky.doctype.whatsapp_settings.whatsapp_settings": self.controller})
		self.patcher.start()
		self.addCleanup(self.patcher.stop)
		for name in ("errors", "phone", "template", "diagnostics", "media"):
			module = load("_whatsapp_" + name, APP / "whatsapp" / (name + ".py"))
			self.patcher_values = patch.dict(sys.modules, {"c4sky.whatsapp." + name: module})
			self.patcher_values.start()
			self.addCleanup(self.patcher_values.stop)
		self.module = load("_whatsapp_messaging_test", APP / "whatsapp/messaging.py")
		self.phone = sys.modules["c4sky.whatsapp.phone"]

	def new_doc(self, doctype):
		doc = Record(encrypted_message=None, invitation=None, last_attempt_at=None, provider_message_id=None)
		doc.save = Mock()

		def insert(**kwargs):
			# Model Frappe's autoname behavior: a supplied name must use set_name.
			self.assertEqual(kwargs.get("set_name"), doc.name)
			self.logs[doc.name] = doc

		doc.insert = Mock(side_effect=insert)
		return doc

	def get_doc(self, first, name=None):
		if isinstance(first, dict):
			return self.logs[first["name"]]
		return self.note if first == "Installation Note" else self.report

	def sql(self, query, params, **kwargs):
		return [self.logs[params[0]]] if "where name=%s for update" in query and params[0] in self.logs else []

	def record(self, purpose="Survey Invitation", source="NOTE-1", payload=None):
		name = self.module._record(self.settings, purpose, source, note=self.note.name,
			report=self.report.name if purpose == "Survey Completion" else None, payload=payload)
		return self.logs[name]

	def webhook(self, **overrides):
		return {"event": "message", "instance_id": "instance4026", "message": {
			"id": "inbound-1", "chat_id": "201119997599@c.us", "text": "شكراً", **overrides}}

	def flat_webhook(self, **overrides):
		return {"id": "false_777000111222@lid_EVENT_1", "to": None, "ack": 2,
			"body": "Test", "from": "777000111222@lid", "phone": "201119997599",
			"chatId": "777000111222@lid", "fromMe": False, "hasMedia": False,
			"participant": None, **overrides}

	def assert_webhook_result(self, result, status, reason, payload_format=None):
		expected = {"status": status, "reason": reason, "handler_version": "5"}
		if payload_format:
			expected["payload_format"] = payload_format
		self.assertEqual(result, expected)

	def prepare_webhook(self, payload=None):
		outgoing = self.record()
		self.module.send_message(outgoing.name)
		self.frappe.request.get_json.return_value = payload or self.webhook()
		self.frappe.db.sql.side_effect = lambda query, params, **kwargs: (
			[Record(installation_note="NOTE-1", encrypted_message=outgoing.encrypted_message,
				provider_message_id=outgoing.provider_message_id)] if "where purpose in" in query else self.sql(query, params, **kwargs)
		)
		return outgoing

	def test_phone_normalization_and_rejection(self):
		for value in ("01119997599", "+20 111 999 7599", "00201119997599", "201119997599@c.us", "٠١١١٩٩٩٧٥٩٩"):
			self.assertEqual(self.phone.normalize_mobile(value), "201119997599")
		self.assertEqual(self.phone.normalize_mobile("01006676145"), "201006676145")
		self.assertEqual(self.phone.normalize_mobile("14155552671@c.us"), "14155552671")
		for value in (None, "", "123", "201119997599@g.us", "123@lid", "abc", "0111999759"):
			with self.subTest(value=value), self.assertRaises(ValueError):
				self.phone.normalize_mobile(value)

	def test_submission_records_once_and_enqueues_only_after_commit(self):
		self.module.on_installation_submit(self.note)
		self.module.on_installation_submit(self.note)
		self.assertEqual(len(self.logs), 1)
		self.frappe.enqueue.assert_not_called()
		self.assertEqual(len(self.after_commit), 1)
		self.after_commit[0]()
		self.frappe.enqueue.assert_called_once()
		self.assertEqual(self.callbacks_provider.send_text.call_count, 0)

	def test_integration_failure_rolls_back_only_savepoint(self):
		self.frappe.new_doc.side_effect = RuntimeError("broken integration")
		self.module.on_installation_submit(self.note)
		self.frappe.db.rollback.assert_called_once_with(save_point="whatsapp_event")
		self.frappe.db.commit.assert_not_called()

	def test_disabled_automation_does_not_create_outbox(self):
		self.settings.send_on_installation_submit = 0
		self.module.on_installation_submit(self.note)
		self.assertEqual(self.logs, {})

	def test_test_mode_never_sends_customer_number_and_marks_test(self):
		log = self.record()
		self.module.send_message(log.name)
		args = self.callbacks_provider.send_text.call_args.args
		self.assertEqual(args[0], "201119997599")
		self.assertIn("[TEST / اختبار]", args[1])
		self.assertEqual(args[2], log.name)
		self.assertEqual(log.status, "Provider Queued")
		self.assertEqual(log.provider_message_id, "provider-id-1")
		self.frappe.db.commit.assert_called_once()
		self.module.send_message(log.name)
		self.assertEqual(self.callbacks_provider.send_text.call_count, 1)

	def test_normal_mode_sends_source_mobile(self):
		self.settings.test_mode = 0
		log = self.record()
		self.module.send_message(log.name)
		self.assertEqual(self.callbacks_provider.send_text.call_args.args[0], "201012345678")

	def test_invalid_test_number_never_falls_back_to_customer(self):
		self.settings.test_mobile_number = ""
		log = self.record()
		self.module.send_message(log.name)
		self.assertEqual(log.status, "Failed")
		self.callbacks_provider.send_text.assert_not_called()

	def test_old_live_job_is_skipped_if_test_mode_enabled_before_send(self):
		self.settings.test_mode = 0
		log = self.record()
		self.settings.test_mode = 1
		self.module.send_message(log.name)
		self.assertEqual(log.status, "Skipped")
		self.callbacks_provider.send_text.assert_not_called()

	def test_test_job_is_never_promoted_to_customer_after_test_mode_disabled(self):
		log = self.record()
		self.settings.test_mode = 0
		self.module.send_message(log.name)
		self.assertEqual(self.callbacks_provider.send_text.call_args.args[0], "201119997599")

	def test_retry_keeps_frozen_body_recipient_and_idempotency_key(self):
		log = self.record()
		self.callbacks_provider.send_text.side_effect = self.module.ProviderError("NETWORK_ERROR", True)
		self.module.send_message(log.name)
		first = self.callbacks_provider.send_text.call_args
		self.assertEqual(log.status, "Failed")
		self.assertEqual(log.retryable, True)
		self.assertEqual(log.next_retry_at, NOW + timedelta(minutes=2))
		self.settings.test_mobile_number = "01000000000"
		self.settings.message_template = "Changed {survey_link}"
		self.callbacks_provider.send_text.side_effect = None
		self.module.send_message(log.name)
		self.assertEqual(self.callbacks_provider.send_text.call_args, first)
		self.assertEqual(log.attempts, 2)

	def test_pausing_and_changing_provider_prevent_network_request(self):
		log = self.record()
		self.settings.enabled = 0
		self.module.send_message(log.name)
		self.assertEqual(log.status, "Paused")
		self.settings.enabled = 1
		self.settings.instance_unique_name = "other"
		self.module.send_message(log.name)
		self.assertEqual(log.last_error, "PROVIDER_CONFIGURATION_CHANGED")
		self.callbacks_provider.send_text.assert_not_called()

	def test_cancelled_source_is_not_sent(self):
		log = self.record()
		self.note.docstatus = 2
		self.module.send_message(log.name)
		self.assertEqual(log.last_error, "NOTE_NOT_SUBMITTED")
		self.callbacks_provider.send_text.assert_not_called()

	def test_completed_invitation_is_not_sent(self):
		self.survey.issue_invitation.return_value = {"status": "completed"}
		log = self.record()
		self.module.send_message(log.name)
		self.assertEqual(log.last_error, "SURVEY_ALREADY_COMPLETED")
		self.callbacks_provider.send_text.assert_not_called()

	def test_frozen_retry_does_not_send_expired_or_changed_customer_invitation(self):
		log = self.record()
		self.callbacks_provider.send_text.side_effect = self.module.ProviderError("NETWORK_ERROR", True)
		self.module.send_message(log.name)
		self.invitation_state.expires_at = NOW - timedelta(seconds=1)
		self.module.send_message(log.name)
		self.assertEqual(log.last_error, "SURVEY_LINK_EXPIRED")
		self.assertEqual(self.callbacks_provider.send_text.call_count, 1)
		self.invitation_state.expires_at = NOW + timedelta(days=1)
		self.invitation_state.customer = "OTHER"
		self.module.send_message(log.name)
		self.assertEqual(log.last_error, "SOURCE_CUSTOMER_CHANGED")
		self.assertEqual(self.callbacks_provider.send_text.call_count, 1)

	def test_crashed_send_retries_only_after_lease_and_stops_after_three(self):
		log = self.record()
		log.status, log.last_attempt_at, log.attempts = "Sending", NOW, 1
		self.module.send_message(log.name)
		self.callbacks_provider.send_text.assert_not_called()
		log.last_attempt_at = NOW - timedelta(minutes=6)
		log.attempts = 3
		self.module.send_message(log.name)
		self.assertEqual(log.last_error, "UNCERTAIN_PROVIDER_RESULT")
		self.callbacks_provider.send_text.assert_not_called()

	def test_completion_notifies_shared_number_not_test_number(self):
		log = self.record("Survey Completion", "CSR-1")
		self.module.send_message(log.name)
		args = self.callbacks_provider.send_text.call_args.args
		self.assertEqual(args[0], "201006676145")
		self.assertIn("4.0 / 5", args[1])
		self.assertIn("/app/installation-note/NOTE-1", args[1])

	def test_only_private_survey_insert_triggers_completion_notification(self):
		self.module.on_survey_response(self.report)
		self.assertEqual(self.logs, {})
		context = self.survey._verified_source.set(self.note)
		try:
			self.module.on_survey_response(self.report)
		finally:
			self.survey._verified_source.reset(context)
		self.assertEqual(len(self.logs), 1)

	def test_webhook_secret_is_required_and_body_key_cannot_override_url(self):
		for supplied in ("", "wrong"):
			self.frappe.request.args = {"key": supplied}
			with self.assertRaises(PermissionError):
				self.module.receive_webhook(key="private-webhook-key")
		self.frappe.request.get_json.assert_not_called()
		self.frappe.request.get_data.assert_not_called()

	def test_unrelated_messages_outgoing_and_group_events_are_ignored(self):
		for overrides in ({"fromMe": True}, {"from_me": "true"}, {"chat_id": "123@g.us"},
				{"chat_id": "123@lid"}, {"text": ""}, {"id": None}):
			self.assertIsNone(self.module.parse_incoming(self.webhook(**overrides), "instance4026"))
		self.assertIsNone(self.module.parse_incoming(self.webhook(), "other"))
		payload = self.webhook(); payload["event"] = "message.any"
		self.assertIsNone(self.module.parse_incoming(payload, "instance4026"))

	def test_customer_reply_is_forwarded_once_to_notification_number(self):
		self.prepare_webhook()
		self.assert_webhook_result(self.module.receive_webhook(), "accepted", "reply_queued")
		self.module.receive_webhook()
		incoming = [log for log in self.logs.values() if log.purpose == "Customer Reply"]
		self.assertEqual(len(incoming), 1)
		self.module.send_message(incoming[0].name)
		args = self.callbacks_provider.send_text.call_args.args
		self.assertEqual(args[0], "201006676145")
		self.assertIn("201119997599", args[1])
		self.assertIn("شكراً", args[1])

	def test_flat_qr_payload_uses_phone_and_body_not_lid(self):
		event = self.module.parse_incoming(self.flat_webhook(), "instance4026")
		self.assertEqual(event, {"id": "false_777000111222@lid_EVENT_1", "sender": "201119997599", "text": "Test"})
		self.assertNotIn("777000111222", event["sender"])

	def test_flat_qr_reply_is_forwarded_once_using_existing_invitation(self):
		self.prepare_webhook(self.flat_webhook())
		self.assert_webhook_result(self.module.receive_webhook(), "accepted", "reply_queued")
		lookup = self.frappe.db.sql.call_args
		self.assertEqual(lookup.args[1], ("201119997599", "instance4026"))
		self.module.receive_webhook()
		incoming = [log for log in self.logs.values() if log.purpose == "Customer Reply"]
		self.assertEqual(len(incoming), 1)
		self.assertEqual(incoming[0].installation_note, "NOTE-1")
		self.module.send_message(incoming[0].name)
		args = self.callbacks_provider.send_text.call_args.args
		self.assertEqual(args[0], "201006676145")
		self.assertIn("Test", args[1])
		self.assertIn("201119997599", args[1])

	def test_flat_qr_does_not_use_lid_as_fallback_for_missing_phone(self):
		for phone in (None, "", "777000111222@lid", "777000111222@g.us", 201119997599):
			with self.subTest(phone=phone):
				self.assertIsNone(self.module.parse_incoming(self.flat_webhook(phone=phone), "instance4026"))

	def test_flat_qr_rejects_outgoing_unknown_direction_groups_and_other_events(self):
		for overrides in ({"fromMe": True}, {"fromMe": "true"}, {"fromMe": None},
			{"from_me": True}, {"id": "true_777000111222@lid_EVENT_2"},
			{"from": "123@g.us"}, {"chatId": "123@g.us"}, {"to": "status@broadcast"},
			{"chatId": "123@newsletter"}, {"participant": "201119997599@c.us"},
			{"event": "message.any"}, {"instance_id": "another_instance"}, {"body": ""}, {"body": None}):
			with self.subTest(overrides=overrides):
				self.assertIsNone(self.module.parse_incoming(self.flat_webhook(**overrides), "instance4026"))
		payload = self.flat_webhook(); del payload["fromMe"]
		self.assertIsNone(self.module.parse_incoming(payload, "instance4026"))
		payload = self.flat_webhook(event="message", instance_id="instance4026")
		self.assertIsNotNone(self.module.parse_incoming(payload, "instance4026"))

	def test_flat_qr_still_requires_webhook_secret_and_excludes_notification_target(self):
		self.prepare_webhook(self.flat_webhook())
		self.frappe.request.args = {"key": "wrong"}
		with self.assertRaises(PermissionError):
			self.module.receive_webhook()
		self.frappe.request.args = {"key": "private-webhook-key"}
		self.frappe.request.get_json.return_value = self.flat_webhook(phone="201006676145")
		self.assert_webhook_result(self.module.receive_webhook(), "ignored", "notification_sender")
		self.assertFalse(any(log.purpose == "Customer Reply" for log in self.logs.values()))

	def test_webhook_reports_each_disabled_gate_without_reading_payload(self):
		for field, value, reason in (("enabled", 0, "whatsapp_disabled"),
			("forward_customer_replies", 0, "forwarding_disabled"), ("provider", "Other", "provider_mismatch")):
			original = self.settings[field]
			self.settings[field] = value
			self.assert_webhook_result(self.module.receive_webhook(), "ignored", reason)
			self.settings[field] = original
		self.frappe.request.get_json.assert_not_called()
		self.frappe.request.get_data.assert_not_called()

	def test_original_json_bytes_take_priority_over_changed_cached_object(self):
		original = self.flat_webhook(body="اختبار Test 3", fromMe=False)
		self.prepare_webhook(original)
		self.frappe.request.get_data.side_effect = None
		self.frappe.request.get_data.return_value = json.dumps(original, ensure_ascii=False).encode("utf-8")
		self.frappe.request.get_json.return_value = {"body": "changed cached object"}
		self.assert_webhook_result(self.module.receive_webhook(), "accepted", "reply_queued")
		self.frappe.request.get_data.assert_called_once_with(cache=True)
		self.frappe.request.get_json.assert_not_called()
		incoming = [log for log in self.logs.values() if log.purpose == "Customer Reply"]
		self.assertEqual(len(incoming), 1)
		self.module.send_message(incoming[0].name)
		self.assertIn("اختبار Test 3", self.callbacks_provider.send_text.call_args.args[1])

	def test_direction_normalizes_explicit_booleans_and_text_without_guessing(self):
		for value in (False, 0, "false", "False", " FALSE ", "0", " 0 "):
			with self.subTest(value=value):
				self.assertIsNotNone(self.module.parse_incoming(self.flat_webhook(fromMe=value), "instance4026"))
		for value in (True, 1, "true", "True", " TRUE ", "1", " 1 "):
			with self.subTest(value=value):
				self.assertEqual(self.module._parse_incoming(self.flat_webhook(fromMe=value), "instance4026")[1], "outgoing_message")
		for value in (None, "", "no", "unknown", 0.0, [], {}):
			with self.subTest(value=value):
				self.assertEqual(self.module._parse_incoming(self.flat_webhook(fromMe=value), "instance4026")[1], "unknown_direction")
		for key in ("from_me", "is_from_me"):
			payload = self.flat_webhook(); del payload["fromMe"]
			payload[key] = " False "
			self.assertIsNotNone(self.module.parse_incoming(payload, "instance4026"))

	def test_known_wrappers_preserve_metadata_and_match_same_message(self):
		payload = self.flat_webhook()
		expected = self.module.parse_incoming(payload, "instance4026")
		for wrapped in ({"payload": payload}, {"data": payload}, {"data": {"payload": payload}},
			{"event": "message", "instance_id": "instance4026", "payload": payload},
			{"data": self.webhook()}):
			with self.subTest(wrapped=wrapped):
				event = self.module.parse_incoming(wrapped, "instance4026")
				self.assertIsNotNone(event)
				self.assertEqual(event["sender"], expected["sender"])

	def test_wrapped_reply_queues_once_and_forwards_to_shared_number(self):
		self.prepare_webhook({"event": "message", "instance_id": "instance4026",
			"data": {"payload": self.flat_webhook(fromMe="False")}})
		self.assert_webhook_result(self.module.receive_webhook(), "accepted", "reply_queued")
		self.assert_webhook_result(self.module.receive_webhook(), "ignored", "duplicate_message")
		incoming = [log for log in self.logs.values() if log.purpose == "Customer Reply"]
		self.assertEqual(len(incoming), 1)
		self.module.send_message(incoming[0].name)
		self.assertEqual(self.callbacks_provider.send_text.call_args.args[0], "201006676145")

	def test_any_wrapper_can_reject_outgoing_group_or_conflicting_metadata(self):
		payload = self.flat_webhook()
		cases = (({"fromMe": "True", "data": payload}, "outgoing_message"),
			({"id": "true_OUT", "data": payload}, "outgoing_message"),
			({"fromMe": False, "data": self.flat_webhook(fromMe=True)}, "outgoing_message"),
			({"event": "message.any", "payload": payload}, "unsupported_event"),
			({"instance_id": "Other", "payload": payload}, "instance_mismatch"),
			({"data": self.flat_webhook(instance_id="Other")}, "instance_mismatch"),
			({"from": "123@g.us", "data": payload}, "group_or_broadcast"),
			({"data": self.flat_webhook(chatId="123@g.us")}, "group_or_broadcast"),
			({"fromMe": None, "data": payload}, "unknown_direction"),
			({"data": payload, "payload": payload}, "ambiguous_payload"),
			({"body": "another message", "payload": payload}, "ambiguous_payload"),
			({"data": []}, "unsupported_message_shape"))
		for wrapped, reason in cases:
			with self.subTest(reason=reason):
				self.assertEqual(self.module._parse_incoming(wrapped, "instance4026"), (None, reason))
		for _ in range(6): payload = {"data": payload}
		self.assertEqual(self.module._parse_incoming(payload, "instance4026"), (None, "envelope_too_deep"))

	def test_raw_body_size_and_invalid_json_do_not_fall_back_to_cached_payload(self):
		self.frappe.request.get_data.side_effect = None
		for raw in (b'{"body":"PRIVATE_57"', b'\xff'):
			with self.subTest(raw=raw):
				self.frappe.request.get_data.return_value = raw
				response = self.module.receive_webhook()
				self.assert_webhook_result(response, "ignored", "invalid_json", "empty_or_non_json")
				self.assertNotIn("PRIVATE_57", json.dumps(response))
		self.frappe.request.get_data.return_value = b" " * 65537
		with self.assertRaisesRegex(ValueError, "too large"):
			self.module.receive_webhook()
		self.frappe.request.get_json.assert_not_called()
		self.assertEqual(self.logs, {})

	def test_webhook_reports_parser_rejection_without_returning_message_data(self):
		cases = (({"event": "message.any"}, "unsupported_event"),
			({"instance_id": "Other"}, "instance_mismatch"), ({"message": "bad shape"}, "ambiguous_payload"),
			({"fromMe": None}, "unknown_direction"), ({"fromMe": True}, "outgoing_message"),
			({"chatId": "123@g.us"}, "group_or_broadcast"), ({"id": None}, "invalid_message_id"),
			({"body": None}, "empty_or_nontext_message"), ({"phone": None}, "invalid_sender_phone"))
		for overrides, reason in cases:
			with self.subTest(reason=reason):
				payload = self.flat_webhook(**overrides)
				payload["private_debug"] = "API_SECRET_72 https://private.example/#token=PRIVATE_91"
				self.frappe.request.get_json.return_value = payload
				result = self.module.receive_webhook()
				self.assert_webhook_result(result, "ignored", reason, "json_object")
				self.assertNotIn("API_SECRET_72", json.dumps(result))
				self.assertNotIn("PRIVATE_91", json.dumps(result))
				self.assertNotIn("201119997599", json.dumps(result))

	def test_webhook_reports_safe_payload_format_for_non_object_requests(self):
		for payload, mimetype, expected in (("PRIVATE_BODY_52", "application/json", "json_string"),
			([], "application/json", "json_array"), (None, "application/x-www-form-urlencoded", "form_data"),
			(None, "multipart/form-data", "form_data"), (None, "text/plain", "empty_or_non_json")):
			with self.subTest(mimetype=mimetype, expected=expected):
				self.frappe.request.mimetype = mimetype
				self.frappe.request.get_json.return_value = payload
				result = self.module.receive_webhook()
				self.assert_webhook_result(result, "ignored", "unsupported_payload", expected)
				self.assertNotIn("PRIVATE_BODY_52", json.dumps(result))
		self.assertEqual(self.logs, {})

	def test_webhook_duplicate_has_explicit_reason_and_no_second_outbox_job(self):
		self.prepare_webhook(self.flat_webhook())
		self.assert_webhook_result(self.module.receive_webhook(), "accepted", "reply_queued")
		callbacks = len(self.after_commit)
		self.assert_webhook_result(self.module.receive_webhook(), "ignored", "duplicate_message")
		self.assertEqual(len(self.after_commit), callbacks)
		self.assertEqual(len([log for log in self.logs.values() if log.purpose == "Customer Reply"]), 1)

	def test_notification_target_outbound_echo_and_unknown_sender_not_forwarded(self):
		outgoing = self.prepare_webhook()
		self.frappe.request.get_json.return_value = self.webhook(chat_id="201006676145")
		self.assert_webhook_result(self.module.receive_webhook(), "ignored", "notification_sender")
		self.frappe.request.get_json.return_value = self.webhook(text=json.loads(outgoing.encrypted_message[4:])["text"])
		self.assert_webhook_result(self.module.receive_webhook(), "ignored", "outgoing_echo")
		self.frappe.request.get_json.return_value = self.webhook(id="provider-id-1")
		self.assert_webhook_result(self.module.receive_webhook(), "ignored", "outgoing_echo")
		self.frappe.db.sql.return_value = []
		self.frappe.db.sql.side_effect = None
		self.frappe.request.get_json.return_value = self.webhook()
		self.assert_webhook_result(self.module.receive_webhook(), "ignored", "no_matching_invitation")

	def test_ambiguous_number_does_not_claim_one_installation(self):
		self.prepare_webhook()
		self.frappe.db.sql.side_effect = lambda *args, **kwargs: [
			Record(installation_note=note, provider_message_id="out", encrypted_message='ENC:{"text":"invitation"}')
			for note in ("NOTE-1", "NOTE-2")]
		self.module.receive_webhook()
		log = [row for row in self.logs.values() if row.purpose == "Customer Reply"][0]
		self.assertIsNone(log.installation_note)
		self.assertIn("أكثر من طلب", log.encrypted_message)

	def test_scheduler_recovers_outbox_and_filters_bounded_retries(self):
		self.frappe.db.sql.side_effect = None
		self.frappe.db.sql.return_value = [Record(name="WA-pending")]
		self.module.dispatch_pending()
		self.assertIn("attempts<3", self.frappe.db.sql.call_args.args[0])
		self.frappe.enqueue.assert_called_once()

	def test_manual_test_always_uses_test_lane_and_requires_manager(self):
		self.settings.test_mode = 0
		self.module.send_test_survey("NOTE-1")
		self.assertTrue(next(iter(self.logs.values())).test_mode)
		self.controller.settings_for_manager.side_effect = PermissionError
		with self.assertRaises(PermissionError):
			self.module.send_test_survey("NOTE-1")

	def test_retry_reuses_existing_log_and_requires_manager(self):
		log = self.record(); log.status = "Failed"
		self.assertEqual(self.module.retry_message(log.name), {"message_log": log.name})
		self.assertEqual(log.status, "Pending")
		self.assertEqual(len(self.logs), 1)
		self.controller.settings_for_manager.side_effect = PermissionError
		with self.assertRaises(PermissionError):
			self.module.retry_message(log.name)

	def test_template_does_not_allow_attributes_conversions_or_missing_link(self):
		for template in ("No link", "{customer_name.__class__} {survey_link}", "{survey_link!r}", "{survey_link:>50000}", "{"):
			with self.subTest(template=template), self.assertRaises(ValueError):
				self.module.validate_template(template)

	def test_preparation_error_shows_stage_and_type_without_sensitive_exception_text(self):
		log = self.record()
		secret = "API_SECRET_6q71 https://private.example/customer-feedback#token=PRIVATE_TOKEN_73"
		self.survey.issue_invitation.side_effect = RuntimeError(secret)
		self.module.send_message(log.name)
		self.assertEqual(log.status, "Failed")
		self.assertEqual(log.last_error, "CREATE_SURVEY_INVITATION__RuntimeError")
		self.assertEqual(log.attempts, 0)
		self.assertEqual(log.retryable, False)
		self.callbacks_provider.send_text.assert_not_called()
		self.frappe.db.commit.assert_not_called()
		arguments = self.frappe.logger.return_value.error.call_args
		self.assertNotIn("API_SECRET_6q71", str(arguments))
		self.assertNotIn("PRIVATE_TOKEN_73", str(arguments))
		self.assertNotIn("private.example", str(arguments))
		self.assertNotIn(str(APP), str(arguments))
		self.assertNotIn("exc_info", arguments.kwargs)
		self.assertIn("CREATE_SURVEY_INVITATION", str(arguments))
		self.assertIn("messaging.py:", str(arguments))

	def test_missing_worker_import_has_specific_diagnostic(self):
		log = self.record()
		del self.survey.issue_invitation
		self.module.send_message(log.name)
		self.assertEqual(log.last_error, "LOAD_SURVEY_CODE__ImportError")
		self.assertEqual(log.attempts, 0)
		self.callbacks_provider.send_text.assert_not_called()

	def test_retry_after_preparation_failure_uses_same_message_log_and_key(self):
		log = self.record()
		self.survey.issue_invitation.side_effect = TypeError("hidden input")
		self.module.send_message(log.name)
		self.survey.issue_invitation.side_effect = None
		self.module.retry_message(log.name)
		self.module.send_message(log.name)
		self.assertEqual(log.status, "Provider Queued")
		self.assertEqual(len(self.logs), 1)
		self.assertEqual(self.callbacks_provider.send_text.call_args.args[2], log.name)
		self.assertEqual(log.attempts, 1)

	def test_decryption_error_does_not_log_frozen_payload(self):
		log = self.record()
		log.encrypted_message = "ENC:PRIVATE_PAYLOAD_53"
		self.module.send_message(log.name)
		self.assertEqual(log.last_error, "DECRYPT_PAYLOAD__JSONDecodeError")
		self.assertNotIn("PRIVATE_PAYLOAD_53", str(self.frappe.logger.return_value.error.call_args))
		self.callbacks_provider.send_text.assert_not_called()

	def test_diagnostic_logger_failure_does_not_hide_sending_error(self):
		log = self.record()
		self.survey.issue_invitation.side_effect = AttributeError("private value")
		self.frappe.logger.side_effect = RuntimeError("logging unavailable")
		self.module.send_message(log.name)
		self.assertEqual(log.last_error, "CREATE_SURVEY_INVITATION__AttributeError")
		self.assertEqual(log.status, "Failed")

	def test_provider_result_save_failure_keeps_idempotency_key_for_retry(self):
		log = self.record()
		log.save.side_effect = [None, RuntimeError("private response"), None]
		self.module.send_message(log.name)
		self.assertEqual(log.last_error, "SAVE_PROVIDER_RESULT__RuntimeError")
		first_call = self.callbacks_provider.send_text.call_args
		log.save.side_effect = None
		self.module.retry_message(log.name)
		self.module.send_message(log.name)
		self.assertEqual(log.status, "Provider Queued")
		self.assertEqual(self.callbacks_provider.send_text.call_args, first_call)

	def test_migration_seeds_test_mode_and_numbers_without_enabling_sending(self):
		migration = load("_whatsapp_migration_test", APP / "whatsapp/migration.py")
		self.frappe.db.sql.side_effect = None
		self.frappe.db.sql.return_value = []
		self.frappe.get_doc.side_effect = None
		self.frappe.get_doc.return_value = Mock()
		migration.execute()
		values = {call.args[1]: call.args[2] for call in self.frappe.db.set_single_value.call_args_list}
		self.assertEqual(values, {"test_mode": 1, "test_mobile_number": "01119997599", "notification_mobile_number": "01006676145"})
		self.callbacks_provider.send_text.assert_not_called()

	def test_migration_preserves_existing_settings(self):
		migration = load("_whatsapp_migration_test", APP / "whatsapp/migration.py")
		self.frappe.db.sql.side_effect = None
		self.frappe.db.sql.return_value = [("existing-value",)]
		self.frappe.get_doc.side_effect = None
		self.frappe.get_doc.return_value = Mock()
		migration.execute()
		self.frappe.db.set_single_value.assert_not_called()


if __name__ == "__main__":
	unittest.main()
