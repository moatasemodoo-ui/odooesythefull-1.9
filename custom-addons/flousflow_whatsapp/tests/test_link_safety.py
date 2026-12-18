# -*- coding: utf-8 -*-
"""Link safety (2026-11-30): inbound WhatsApp content is untrusted.

Covers the render-layer defence added after the owner's report that a
booby-trapped WhatsApp message must never compromise the system:

- URL detection on message bodies (the inbox renders bodies as plain
  text only; this flag drives the warning chip).
- Dangerous-extension detection on attachment filenames, including
  double extensions.
- ``inbox_load_messages`` attaches the localized warning labels to
  INBOUND rows only; outbound rows are untouched.
"""
import base64

from odoo.addons.flousflow_whatsapp.models.message import (
    filename_has_dangerous_extension,
)
from odoo.addons.flousflow_whatsapp.tests.common import WhatsAppCommon


class TestLinkSafety(WhatsAppCommon):
    def _make_message(self, conversation, **values):
        values.setdefault("direction", "inbound")
        values.setdefault("source", "customer")
        values.setdefault("message_type", "text")
        values.setdefault("state", "received")
        return self.env["flousflow.whatsapp.message"].create(
            dict(values, conversation_id=conversation.id)
        )

    def _make_attachment(self, name, mimetype="application/octet-stream"):
        return self.env["ir.attachment"].create(
            {
                "name": name,
                "datas": base64.b64encode(b"link-safety-probe"),
                "mimetype": mimetype,
                "res_model": "flousflow.whatsapp.message",
            }
        )

    def test_url_detection(self):
        conversation = self._new_conversation()
        cases = [
            ("Win now: https://evil.example/prize", True),
            ("visit www.evil.example today", True),
            ("HTTP://EXAMPLE.COM/Path", True),
            ("Your code is 123456", False),
            ("Call me on +201000000000", False),
            ("", False),
            (False, False),
        ]
        for body, expected in cases:
            message = self._make_message(conversation, body=body or False)
            self.assertEqual(
                message.has_external_url,
                expected,
                "body=%r should%s contain a URL"
                % (body, "" if expected else " not"),
            )

    def test_dangerous_extension_detection(self):
        dangerous = [
            "invoice.pdf.exe",
            "invoice.exe.pdf",
            "setup.apk",
            "update.msi",
            "run.bat",
            "script.ps1",
            "page.html",
            "image.svg",
            "tool.JAR",
            "folder/archive.scr",
        ]
        safe = [
            "invoice.pdf",
            "photo.jpg",
            "photo.png",
            "document.docx",
            "sheet.xlsx",
            "voice.ogg",
            "noextension",
            "my.file.backup",
        ]
        for name in dangerous:
            self.assertTrue(
                filename_has_dangerous_extension(name), "%s must be flagged" % name
            )
        for name in safe:
            self.assertFalse(
                filename_has_dangerous_extension(name), "%s must be safe" % name
            )
        self.assertFalse(filename_has_dangerous_extension(False))
        self.assertFalse(filename_has_dangerous_extension(""))

    def test_attachment_dangerous_compute(self):
        conversation = self._new_conversation()
        bad = self._make_message(
            conversation,
            message_type="document",
            attachment_id=self._make_attachment("invoice.pdf.exe").id,
        )
        good = self._make_message(
            conversation,
            message_type="document",
            attachment_id=self._make_attachment(
                "invoice.pdf", mimetype="application/pdf"
            ).id,
        )
        self.assertTrue(bad.attachment_dangerous)
        self.assertFalse(good.attachment_dangerous)

    def test_inbox_payload_labels_inbound_only(self):
        conversation = self._new_conversation()
        inbound = self._make_message(
            conversation,
            body="Open https://evil.example/now",
            message_type="document",
            attachment_id=self._make_attachment("prize.apk").id,
        )
        outbound = self.env["flousflow.whatsapp.message"].create(
            {
                "conversation_id": conversation.id,
                "direction": "outbound",
                "source": "odoo",
                "message_type": "text",
                "body": "Our offer: https://example.com/offer",
                "state": "sent",
            }
        )
        payload = self.env["flousflow.whatsapp.message"].inbox_load_messages(
            conversation.id
        )
        rows = {row["id"]: row for row in payload["messages"]}
        self.assertIn(inbound.id, rows)
        self.assertIn(outbound.id, rows)
        # Inbound: flags set and labels attached (English in this suite,
        # which pins lang=en_US in WhatsAppCommon.setUpClass).
        self.assertTrue(rows[inbound.id]["has_external_url"])
        self.assertTrue(rows[inbound.id]["attachment_dangerous"])
        self.assertEqual(
            rows[inbound.id]["external_url_warning"],
            "External link — do not open it unless you trust the sender",
        )
        self.assertEqual(
            rows[inbound.id]["attachment_danger_label"],
            "Potentially dangerous file",
        )
        # Outbound: the raw detection flag may be set, but NO warning
        # labels — company messages render exactly as before.
        self.assertFalse(rows[outbound.id]["external_url_warning"])
        self.assertFalse(rows[outbound.id]["attachment_danger_label"])
