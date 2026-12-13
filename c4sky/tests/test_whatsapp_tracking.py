"""Provider status is confirmation only; query failures never resend a message."""

import sys
import unittest
from datetime import timedelta
from unittest.mock import Mock, patch

from c4sky.tests import test_whatsapp_messaging as fixtures


class TestWhatsAppTracking(unittest.TestCase):
	def setUp(self):
		self.base = fixtures.TestWhatsAppMessaging()
		self.base.setUp()
		self.addCleanup(self.base.doCleanups)
		self.patch = patch.dict(sys.modules, {"c4sky.whatsapp.messaging": self.base.module})
		self.patch.start()
		self.addCleanup(self.patch.stop)
		self.module = fixtures.load("_whatsapp_tracking_test", fixtures.APP / "whatsapp/tracking.py")
		self.provider = self.base.callbacks_provider
		self.provider.get_message_status.return_value = {"status": "delivered", "ack": 2,
			"delivered_at": "2026-12-13T12:00:03Z", "read_at": None}
		self.log = self.base.record()
		self.base.module.send_message(self.log.name)

	def test_status_refresh_uses_provider_uuid_and_records_confirmation(self):
		self.module.refresh_message_status(self.log.name)
		self.assertEqual(self.log.status, "Delivered")
		self.assertEqual(self.log.provider_status, "delivered")
		self.assertEqual(self.log.provider_ack, 2)
		self.assertEqual(self.log.provider_delivered_at, "2026-12-13T12:00:03Z")
		self.assertEqual(self.log.last_status_check_at, fixtures.NOW)
		self.assertEqual(self.log.next_status_check_at, fixtures.NOW + timedelta(minutes=5))
		self.provider.get_message_status.assert_called_once_with("provider-id-1")
		self.assertEqual(self.provider.send_text.call_count, 1)

	def test_ack_alone_does_not_claim_delivery_or_reading(self):
		self.provider.get_message_status.return_value = {"status": "pending", "ack": 3}
		self.module.refresh_message_status(self.log.name)
		self.assertEqual(self.log.status, "Provider Queued")
		self.assertEqual(self.log.provider_ack, 3)

	def test_receipts_only_advance_from_explicit_status(self):
		for current, reported, expected in (("Provider Queued", "sent", "Sent"),
			("Sent", "delivered", "Delivered"), ("Delivered", "read", "Read"), ("Read", "played", "Played"),
			("Read", "pending", "Read"), ("Delivered", "failed", "Delivered"),
			("Provider Queued", "unknown", "Provider Queued"), ("Delivery Failed", "pending", "Delivery Failed")):
			self.assertEqual(self.module.confirmed_state(current, reported), expected)

	def test_query_failure_has_separate_error_and_never_resends(self):
		self.provider.get_message_status.side_effect = self.base.module.ProviderError("STATUS_HTTP_404")
		self.module.refresh_message_status(self.log.name)
		self.assertEqual(self.log.status, "Provider Queued")
		self.assertEqual(self.log.status_check_error, "STATUS_HTTP_404")
		self.assertIsNone(self.log.last_error)
		self.assertEqual(self.log.attempts, 1)
		self.assertEqual(self.provider.send_text.call_count, 1)

	def test_provider_failure_is_distinct_from_pre_acceptance_failure(self):
		self.provider.get_message_status.return_value = {"status": "failed"}
		self.module.refresh_message_status(self.log.name)
		self.assertEqual(self.log.status, "Delivery Failed")
		self.base.module.send_message(self.log.name)
		self.assertEqual(self.provider.send_text.call_count, 1)
		with self.assertRaises(ValueError):
			self.base.module.retry_message(self.log.name)

	def test_wrong_instance_and_disabled_settings_do_not_query(self):
		self.base.settings.instance_unique_name = "other"
		self.module.refresh_message_status(self.log.name)
		self.assertEqual(self.log.status_check_error, "STATUS_CONFIGURATION_CHANGED")
		self.provider.get_message_status.assert_not_called()
		self.base.settings.enabled = 0
		self.module.refresh_message_status(self.log.name)
		self.provider.get_message_status.assert_not_called()

	def test_check_frequency_backs_off(self):
		self.log.status_check_count = 12
		self.module.refresh_message_status(self.log.name)
		self.assertEqual(self.log.next_status_check_at, fixtures.NOW + timedelta(minutes=30))

	def test_scheduler_limits_polling_to_recent_accepted_messages(self):
		self.base.frappe.db.sql.side_effect = None
		self.base.frappe.db.sql.return_value = [fixtures.Record(name=self.log.name)]
		self.module.queue_status_refreshes()
		query, values = self.base.frappe.db.sql.call_args.args
		self.assertIn("'Provider Queued','Sent','Delivered'", query)
		self.assertEqual(values[0], fixtures.NOW - timedelta(hours=48))
		self.base.frappe.enqueue.assert_called_once()

	def test_manual_refresh_requires_system_manager(self):
		self.base.controller.settings_for_manager.side_effect = PermissionError
		with self.assertRaises(PermissionError):
			self.module.refresh_status(self.log.name)
		self.provider.get_message_status.assert_not_called()

	def test_failed_result_save_can_be_reconciled_using_known_provider_id_without_send(self):
		self.log.status = "Failed"
		self.log.last_error = "SAVE_PROVIDER_RESULT__RuntimeError"
		self.module.refresh_message_status(self.log.name)
		self.assertEqual(self.log.status, "Delivered")
		self.assertIsNone(self.log.last_error)
		self.assertEqual(self.provider.send_text.call_count, 1)

	def test_authorized_manual_refresh_checks_log_permission_and_queries_provider(self):
		self.log.check_permission = Mock()
		get_doc = self.base.get_doc
		self.base.frappe.get_doc.side_effect = lambda first, name=None: (
			self.log if first == "WhatsApp Message Log" else get_doc(first, name))
		self.module.refresh_status(self.log.name)
		self.log.check_permission.assert_called_once_with("read")
		self.assertEqual(self.log.status, "Delivered")
