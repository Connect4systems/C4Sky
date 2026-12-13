"""Incoming image, voice and file transfer without fetching real customer media."""

import hashlib
import json
import sys
import types
import unittest
from unittest.mock import Mock, patch

from c4sky.tests import test_whatsapp_messaging as fixtures


class TestWhatsAppMedia(unittest.TestCase):
	def setUp(self):
		self.base = fixtures.TestWhatsAppMessaging()
		self.base.setUp()
		self.addCleanup(self.base.doCleanups)
		self.module = self.base.module
		self.media = sys.modules["c4sky.whatsapp.media"]
		self.base.settings.forward_media_replies = 1
		self.base.settings.media_max_mb = 20
		self.base.settings.media_download_hosts = "storage.example.com"
		self.url = "https://storage.example.com/customer/reply.jpeg?signature=PRIVATE_SIGNATURE"
		self.descriptor = {"kind": "image", "mimetype": "image/jpeg", "url": self.url, "filename": None}
		self.provider = self.base.callbacks_provider
		self.provider.send_media.return_value = "media-provider-id"

	def incoming(self, mime="image/jpeg", filename=None):
		return self.base.flat_webhook(body=None, hasMedia=True, media={"url": self.url, "mimetype": mime, "filename": filename})

	def attachment_log(self, mime="image/jpeg"):
		self.base.prepare_webhook(self.incoming(mime))
		self.base.assert_webhook_result(self.module.receive_webhook(), "accepted", "reply_queued")
		return next(log for log in self.base.logs.values() if log.purpose == "Customer Attachment")

	def test_observed_image_voice_and_pdf_payloads_parse_without_text(self):
		for mime, kind in (("image/jpeg", "image"), ("audio/ogg; codecs=opus", "voice"), ("application/pdf", "file")):
			with self.subTest(mime=mime):
				event = self.module.parse_incoming(self.incoming(mime), "instance4026")
				self.assertEqual(event["text"], "")
				self.assertEqual(event["media"]["kind"], kind)
				self.assertNotIn(";", event["media"]["mimetype"])

	def test_media_has_linked_metadata_and_separate_idempotent_upload(self):
		log = self.attachment_log()
		self.module.receive_webhook()
		self.assertEqual(len([row for row in self.base.logs.values() if row.purpose == "Customer Attachment"]), 1)
		parent = self.base.logs[log.related_message_log]
		self.assertEqual(parent.purpose, "Customer Reply")
		self.assertNotIn("PRIVATE_SIGNATURE", json.loads(parent.encrypted_message[4:])["text"])
		with patch.object(self.module, "fetch_media", return_value={"kind": "image", "mimetype": "image/jpeg", "filename": "reply.jpg", "data": b"image-bytes"}):
			self.module.send_message(log.name)
		self.assertEqual(log.status, "Provider Queued")
		self.assertEqual(log.provider_message_id, "media-provider-id")
		self.assertEqual(self.provider.send_media.call_args.args[0], "201006676145")
		self.assertEqual(self.provider.send_media.call_args.args[3], log.name)
		self.assertNotEqual(log.name, parent.name)

	def test_media_failure_queues_separate_notice_without_exposing_signed_url(self):
		log = self.attachment_log()
		with patch.object(self.module, "fetch_media", side_effect=self.module.ProviderError("MEDIA_DOWNLOAD_UNAVAILABLE")):
			self.module.send_message(log.name)
		self.assertEqual(log.status, "Failed")
		notice = next(row for row in self.base.logs.values() if row.purpose == "Attachment Notice")
		self.assertEqual(notice.related_message_log, log.name)
		self.assertNotIn("PRIVATE_SIGNATURE", json.loads(notice.encrypted_message[4:])["text"])
		self.assertNotEqual(notice.name, log.name)
		self.module.send_message(notice.name)
		self.assertEqual(self.provider.send_text.call_args.args[0], "201006676145")
		self.provider.send_media.assert_not_called()

	def test_uncertain_upload_retries_same_media_key_without_immediate_notice(self):
		log = self.attachment_log("audio/ogg; codecs=opus")
		media = {"kind": "voice", "mimetype": "audio/ogg", "filename": "reply.ogg", "data": b"voice"}
		self.provider.send_media.side_effect = self.module.ProviderError("NETWORK_ERROR", retryable=True)
		with patch.object(self.module, "fetch_media", return_value=media):
			self.module.send_message(log.name)
			self.assertFalse(any(row.purpose == "Attachment Notice" for row in self.base.logs.values()))
			first = self.provider.send_media.call_args
			self.provider.send_media.side_effect = None
			self.module.send_message(log.name)
			self.assertEqual(self.provider.send_media.call_args, first)
		self.assertEqual(log.status, "Provider Queued")

	def test_disabled_media_forwarding_sends_text_notice_only(self):
		self.base.settings.forward_media_replies = 0
		self.base.prepare_webhook(self.incoming())
		self.module.receive_webhook()
		self.assertFalse(any(row.purpose == "Customer Attachment" for row in self.base.logs.values()))
		parent = next(row for row in self.base.logs.values() if row.purpose == "Customer Reply")
		self.assertIn("غير مفعّل", json.loads(parent.encrypted_message[4:])["text"])

	def test_media_never_bypasses_sender_direction_or_group_checks(self):
		for field, value in (("fromMe", True), ("chatId", "123@g.us"), ("phone", None)):
			payload = self.incoming(); payload[field] = value
			self.assertIsNone(self.module.parse_incoming(payload, "instance4026"))

	def test_limits_filename_and_immutable_content_hash(self):
		self.assertEqual(self.media.media_limit("image", 20), 10 * 1024 * 1024)
		self.assertEqual(self.media.media_limit("voice", 20), 16 * 1024 * 1024)
		self.assertEqual(self.media.safe_filename("../../voice.oga", "audio/ogg", "voice"), "voice.ogg")
		with patch.object(self.media, "_download", return_value=b"file bytes"):
			result = self.media.fetch_media(self.descriptor, self.base.settings)
			self.assertEqual(result["data"], b"file bytes")
			self.assertEqual(self.descriptor["sha256"], hashlib.sha256(b"file bytes").hexdigest())
		with patch.object(self.media, "_download", return_value=b"changed file"):
			with self.assertRaisesRegex(self.module.ProviderError, "MEDIA_CONTENT_CHANGED"):
				self.media.fetch_media(self.descriptor, self.base.settings)

	def test_media_migration_seeds_limits_and_hosts_without_enabling_new_feature(self):
		migration = fixtures.load("_media_migration_test", fixtures.APP / "whatsapp/migration.py")
		self.base.frappe.db.sql.side_effect = None
		self.base.frappe.db.sql.return_value = []
		self.base.frappe.get_doc.side_effect = None
		self.base.frappe.get_doc.return_value = Mock()
		migration.initialize_media()
		values = {call.args[1]: call.args[2] for call in self.base.frappe.db.set_single_value.call_args_list}
		self.assertEqual(values["media_max_mb"], 20)
		self.assertIn("r2.cloudflarestorage.com", values["media_download_hosts"])
		self.assertNotIn("forward_media_replies", values)

	def test_only_approved_https_hosts_and_public_addresses_are_downloaded(self):
		urllib = types.ModuleType("urllib3")
		urllib.HTTPSConnectionPool = Mock()
		with patch.dict(sys.modules, {"urllib3": urllib}), patch.object(self.media.socket, "getaddrinfo") as dns:
			for url in ("http://storage.example.com/file", "https://other.example/file", "https://user:pass@storage.example.com/file",
				"https://storage.example.com:444/file", "https://storage.example.com/file#fragment"):
				with self.subTest(url=url), self.assertRaises(self.module.ProviderError):
					self.media._download(url, {"storage.example.com"}, 10)
			dns.assert_not_called()
			for address in ("127.0.0.1", "10.0.0.1", "169.254.169.254", "::1"):
				dns.return_value = [(None, None, None, None, (address, 443))]
				with self.assertRaisesRegex(self.module.ProviderError, "MEDIA_ADDRESS_NOT_ALLOWED"):
					self.media._download(self.url, {"storage.example.com"}, 10)
			urllib.HTTPSConnectionPool.assert_not_called()

	def test_download_pins_ip_verifies_tls_bounds_stream_and_does_not_send_token(self):
		urllib = types.ModuleType("urllib3")
		pool = Mock(); response = Mock(status=200, headers={"Content-Length": "4"})
		response.stream.return_value = [b"ab", b"cd"]
		pool.request.return_value = response
		urllib.HTTPSConnectionPool = Mock(return_value=pool); urllib.Timeout = Mock()
		with patch.dict(sys.modules, {"urllib3": urllib}), patch.object(self.media.socket, "getaddrinfo",
			return_value=[(None, None, None, None, ("8.8.8.8", 443))]):
			self.assertEqual(self.media._download(self.url, {"storage.example.com"}, 4), b"abcd")
			args = urllib.HTTPSConnectionPool.call_args
			self.assertEqual(args.args[0], "8.8.8.8")
			self.assertEqual(args.kwargs["server_hostname"], "storage.example.com")
			self.assertEqual(args.kwargs["assert_hostname"], "storage.example.com")
			self.assertEqual(pool.request.call_args.kwargs["headers"], {"Host": "storage.example.com", "Accept-Encoding": "identity"})
			self.assertFalse(pool.request.call_args.kwargs["redirect"])
			response.headers = {}; response.stream.return_value = [b"12345"]
			with self.assertRaisesRegex(self.module.ProviderError, "MEDIA_TOO_LARGE"):
				self.media._download(self.url, {"storage.example.com"}, 4)
			response.status = 302
			with self.assertRaisesRegex(self.module.ProviderError, "MEDIA_DOWNLOAD_UNAVAILABLE"):
				self.media._download(self.url, {"storage.example.com"}, 4)
