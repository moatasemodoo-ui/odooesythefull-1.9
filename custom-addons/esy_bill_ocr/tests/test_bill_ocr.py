# -*- coding: utf-8 -*-
"""ESY Bill OCR: extraction pipeline with a MOCKED Gemini transport.

Ground truth (the synthetic supplier bill the fake Gemini "reads"):
* vendor «شركة الأفق للتجارة», VAT 300123456700003 — exists, matched by VAT
* bill INV-2026-1187 dated 2026-11-28
* line 1 «أرز بسمتي 5كجم» barcode 6281000000011, 10 x 40.00, tax 15%
  (the product exists under a slightly different name -> barcode wins)
* line 2 «زيت دوار الشمس 1.5لتر» no barcode, 20 x 25.00, tax 15%
  (the product exists under the exact name -> name match)
* line 3 «سكر ناعم 1كجم» barcode 6281000000099, 40 x 5.00, tax 15%
  (no such product -> stays unmatched until the user ticks create)
* subtotal 1100.00, tax 165.00, total 1265.00
"""
import base64
import json
from unittest import mock

from odoo.exceptions import AccessError, UserError
from odoo.tests.common import TransactionCase

from odoo.addons.esy_ai_assistant.services.gemini_client import (
    GeminiClient,
    GeminiError,
)

PNG_1PX = base64.b64encode(
    base64.b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
    )
).decode("ascii")

GROUND_TRUTH = {
    "vendor_name": "شركة الأفق للتجارة",
    "vendor_vat": "300123456700003",
    "invoice_number": "INV-2026-1187",
    "invoice_date": "2026-11-28",
    "currency": "YER",
    "subtotal": 1100.0,
    "tax_total": 165.0,
    "total": 1265.0,
    "lines": [
        {
            "description": "أرز بسمتي 5كجم",
            "barcode": "6281000000011",
            "quantity": 10,
            "unit_price": 40.0,
            "tax_rate": 15,
            "line_total": 400.0,
            "uncertain": False,
        },
        {
            "description": "زيت دوار الشمس 1.5لتر",
            "barcode": None,
            "quantity": 20,
            "unit_price": 25.0,
            "tax_rate": 15,
            "line_total": 500.0,
            "uncertain": False,
        },
        {
            "description": "سكر ناعم 1كجم",
            "barcode": "6281000000099",
            "quantity": 40,
            "unit_price": 5.0,
            "tax_rate": 15,
            "line_total": 200.0,
            "uncertain": True,
        },
    ],
}


def fake_response(payload_dict):
    return {
        "candidates": [
            {
                "content": {
                    "parts": [
                        {"text": json.dumps(payload_dict, ensure_ascii=False)}
                    ]
                }
            }
        ]
    }


class TestBillOcr(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company
        cls.Doc = cls.env["esy.bill.ocr.document"]
        cls.Params = cls.env["ir.config_parameter"].sudo()
        cls.Params.set_param("esy_ai_assistant.gemini_api_key", "test-key")

        cls.tax15 = cls.env["account.tax"].create(
            {
                "name": "Purchase VAT 15% (OCR test)",
                "type_tax_use": "purchase",
                "amount_type": "percent",
                "amount": 15.0,
                "company_id": cls.company.id,
            }
        )
        cls.vendor = cls.env["res.partner"].create(
            {
                "name": "شركة الأفق للتجارة",
                "vat": "300123456700003",
                "supplier_rank": 1,
                "company_type": "company",
            }
        )
        cls.product_rice = cls.env["product.product"].create(
            {
                "name": "أرز بسمتي 5 كجم",  # note: differs from printout
                "barcode": "6281000000011",
                "purchase_ok": True,
            }
        )
        cls.product_oil = cls.env["product.product"].create(
            {
                "name": "زيت دوار الشمس 1.5لتر",
                "purchase_ok": True,
            }
        )

    # -- helpers ---------------------------------------------------------
    def _make_doc(self):
        return self.Doc.create({"file": PNG_1PX, "filename": "bill.png"})

    def _extract_with(self, payload):
        with mock.patch.object(
            GeminiClient, "_post", return_value=fake_response(payload)
        ):
            doc = self._make_doc()
            doc.action_extract()
        return doc

    # -- tests -----------------------------------------------------------
    def test_full_flow_creates_reviewed_draft_bill(self):
        doc = self._extract_with(GROUND_TRUTH)
        self.assertEqual(doc.state, "extracted")
        self.assertEqual(doc.vendor_name, "شركة الأفق للتجارة")
        self.assertEqual(doc.vendor_vat, "300123456700003")
        self.assertEqual(doc.invoice_number, "INV-2026-1187")
        self.assertEqual(str(doc.invoice_date), "2026-11-28")
        self.assertEqual(doc.total_extracted, 1265.0)
        # Vendor matched by VAT, exactly.
        self.assertEqual(doc.partner_id, self.vendor)
        self.assertEqual(doc.partner_match, "vat")
        # Lines + matches.
        self.assertEqual(len(doc.line_ids), 3)
        line1, line2, line3 = doc.line_ids
        self.assertEqual(line1.product_id, self.product_rice)
        self.assertEqual(line1.product_match, "barcode")
        self.assertEqual(line2.product_id, self.product_oil)
        self.assertEqual(line2.product_match, "name")
        self.assertFalse(line3.product_id)
        self.assertEqual(line3.product_match, "none")
        self.assertTrue(line3.uncertain)
        for line in doc.line_ids:
            # Auto-matched to SOME 15% purchase tax of the company
            # (the chart ships one; the suite seeds another — either
            # is a correct match).
            self.assertTrue(line.tax_id)
            self.assertEqual(line.tax_id.type_tax_use, "purchase")
            self.assertEqual(line.tax_id.amount, 15.0)
        self.assertTrue(doc.totals_match)

        # Blocked: line 3 has no product and no explicit create tick.
        sugar_before = self.env["product.product"].search_count(
            [("barcode", "=", "6281000000099")]
        )
        self.assertEqual(sugar_before, 0)
        with self.assertRaises(UserError):
            doc.action_create_bill()
        self.assertFalse(doc.bill_id)
        self.assertEqual(
            self.env["product.product"].search_count(
                [("barcode", "=", "6281000000099")]
            ),
            0,
            "no product may be created without the explicit tick",
        )

        # The printed currency (YER) differs from the company currency
        # (USD): creation is blocked until the user explicitly accepts
        # booking the amounts as-is.
        line3.create_new_product = True
        with self.assertRaises(UserError):
            doc.action_create_bill()
        self.assertFalse(doc.bill_id)
        doc.confirm_currency_mismatch = True
        doc.action_create_bill()
        self.assertEqual(doc.state, "done")
        bill = doc.bill_id
        self.assertTrue(bill)
        self.assertEqual(bill.state, "draft", "the bill must never be posted")
        self.assertEqual(bill.move_type, "in_invoice")
        self.assertEqual(bill.partner_id, self.vendor)
        self.assertEqual(bill.ref, "INV-2026-1187")
        self.assertEqual(str(bill.invoice_date), "2026-11-28")
        self.assertEqual(len(bill.invoice_line_ids), 3)
        amounts = sorted(
            (line.quantity, line.price_unit)
            for line in bill.invoice_line_ids
        )
        self.assertEqual(amounts, [(10.0, 40.0), (20.0, 25.0), (40.0, 5.0)])
        self.assertAlmostEqual(bill.amount_untaxed, 1100.0, places=2)
        self.assertAlmostEqual(bill.amount_tax, 165.0, places=2)
        self.assertAlmostEqual(bill.amount_total, 1265.0, places=2)
        # The newly created product carries the printed barcode.
        sugar = self.env["product.product"].search(
            [("barcode", "=", "6281000000099")]
        )
        self.assertEqual(len(sugar), 1)
        self.assertIn(sugar, bill.invoice_line_ids.mapped("product_id"))
        # Source file attached to the bill.
        attachments = self.env["ir.attachment"].search(
            [("res_model", "=", "account.move"), ("res_id", "=", bill.id)]
        )
        self.assertEqual(len(attachments), 1)

    def test_new_vendor_requires_explicit_tick(self):
        payload = dict(GROUND_TRUTH)
        payload["vendor_name"] = "مؤسسة النور للمواد الغذائية"
        payload["vendor_vat"] = "300999999900003"
        doc = self._extract_with(payload)
        self.assertFalse(doc.partner_id)
        self.assertEqual(doc.partner_match, "none")
        for line in doc.line_ids:
            if not line.product_id:
                line.create_new_product = True
        with self.assertRaises(UserError):
            doc.action_create_bill()
        self.assertFalse(
            self.env["res.partner"].search(
                [("vat", "=", "300999999900003")]
            ),
            "no vendor may be created without the explicit tick",
        )
        doc.create_new_partner = True
        doc.confirm_currency_mismatch = True
        doc.action_create_bill()
        vendor = self.env["res.partner"].search(
            [("vat", "=", "300999999900003")]
        )
        self.assertEqual(len(vendor), 1)
        self.assertEqual(doc.bill_id.partner_id, vendor)
        self.assertEqual(doc.bill_id.state, "draft")

    def test_totals_mismatch_is_flagged(self):
        payload = dict(GROUND_TRUTH)
        payload["total"] = 9999.0
        doc = self._extract_with(payload)
        self.assertEqual(doc.state, "extracted")
        self.assertFalse(doc.totals_match)

    # -- review-blocker regressions (19.0.1.1.0) -------------------------
    def test_totals_mismatch_blocks_creation_until_confirmed(self):
        payload = dict(GROUND_TRUTH)
        payload["total"] = 9999.0
        doc = self._extract_with(payload)
        for line in doc.line_ids:
            if not line.product_id:
                line.create_new_product = True
        doc.confirm_currency_mismatch = True
        with self.assertRaises(UserError):
            doc.action_create_bill()
        self.assertFalse(doc.bill_id)
        doc.confirm_totals_mismatch = True
        doc.action_create_bill()
        self.assertEqual(doc.bill_id.state, "draft")
        # The bill carries the REVIEWED lines, not the printed total.
        self.assertAlmostEqual(doc.bill_id.amount_total, 1265.0, places=2)

    def test_reextract_resets_consent_ticks(self):
        payload = dict(GROUND_TRUTH)
        payload["vendor_name"] = "مؤسسة النور للمواد الغذائية"
        payload["vendor_vat"] = "300999999900003"
        doc = self._extract_with(payload)
        self.assertFalse(doc.partner_id)
        doc.create_new_partner = True
        doc.confirm_currency_mismatch = True
        # Re-extracting different content must NOT inherit the ticks.
        with mock.patch.object(
            GeminiClient, "_post", return_value=fake_response(GROUND_TRUTH)
        ):
            doc.action_extract()
        self.assertFalse(doc.create_new_partner)
        self.assertFalse(doc.confirm_currency_mismatch)
        self.assertEqual(doc.partner_id, self.vendor)
        self.assertEqual(doc.partner_match, "vat")

    def _guard_user(self):
        """A non-superuser with write access to OCR documents.

        The guard checks env.su; the test suite itself runs as the
        superuser (always su), so guard attempts must be made
        with_user() to mean anything.
        """
        return self.env["res.users"].create(
            {
                "name": "Guard OCR User",
                "login": "guard_ocr_user_%s"
                % self.env["res.users"].search_count([]),
                "group_ids": [
                    (
                        6,
                        0,
                        [
                            self.env.ref("base.group_user").id,
                            self.env.ref("account.group_account_invoice").id,
                        ],
                    )
                ],
            }
        )

    def test_state_and_bill_link_are_not_rpc_writable(self):
        doc = self._extract_with(GROUND_TRUTH)
        for line in doc.line_ids:
            if not line.product_id:
                line.create_new_product = True
        doc.confirm_currency_mismatch = True
        doc.action_create_bill()
        bill = doc.bill_id
        with self.assertRaises(UserError):
            doc.with_user(self._guard_user()).write(
                {"state": "extracted", "bill_id": False}
            )
        with self.assertRaises(UserError):
            doc.action_create_bill()
        self.assertEqual(doc.bill_id, bill)
        self.assertEqual(doc.state, "done")

    def test_negative_price_is_blocked(self):
        payload = json.loads(json.dumps(GROUND_TRUTH))
        payload["lines"][2]["unit_price"] = -5.0
        payload["lines"][2]["line_total"] = -200.0
        payload["subtotal"] = 700.0
        payload["tax_total"] = 105.0
        payload["total"] = 805.0
        doc = self._extract_with(payload)
        for line in doc.line_ids:
            if not line.product_id:
                line.create_new_product = True
        doc.confirm_currency_mismatch = True
        with self.assertRaises(UserError):
            doc.action_create_bill()
        self.assertFalse(doc.bill_id)

    def test_tax_amount_must_equal_printed_rate(self):
        tax5 = self.env["account.tax"].create(
            {
                "name": "Purchase VAT 5% (OCR test)",
                "type_tax_use": "purchase",
                "amount_type": "percent",
                "amount": 5.0,
                "company_id": self.company.id,
            }
        )
        doc = self._extract_with(GROUND_TRUTH)
        doc.line_ids[0].tax_id = tax5
        for line in doc.line_ids:
            if not line.product_id:
                line.create_new_product = True
        doc.confirm_currency_mismatch = True
        # Confirm the totals gate too, so the TAX-RATE check is the
        # one that must block here.
        doc.confirm_totals_mismatch = True
        with self.assertRaises(UserError):
            doc.action_create_bill()
        self.assertFalse(doc.bill_id)

    def test_boolean_quantity_is_dropped_not_faked(self):
        payload = json.loads(json.dumps(GROUND_TRUTH))
        payload["lines"][2]["quantity"] = True  # JSON true, not 1
        doc = self._extract_with(payload)
        self.assertEqual(doc.dropped_lines, 1)
        self.assertEqual(len(doc.line_ids), 2)
        doc.confirm_currency_mismatch = True
        with self.assertRaises(UserError):
            doc.action_create_bill()
        doc.confirm_incomplete_lines = True
        # Totals no longer reconcile (a line is missing) — that gate
        # must be confirmed too, independently.
        with self.assertRaises(UserError):
            doc.action_create_bill()
        doc.confirm_totals_mismatch = True
        doc.action_create_bill()
        self.assertEqual(len(doc.bill_id.invoice_line_ids), 2)

    def test_unreadable_date_blocks_until_entered(self):
        payload = dict(GROUND_TRUTH)
        payload["invoice_date"] = "2026-13-45"
        doc = self._extract_with(payload)
        self.assertFalse(doc.invoice_date)
        self.assertEqual(doc.invoice_date_raw, "2026-13-45")
        for line in doc.line_ids:
            if not line.product_id:
                line.create_new_product = True
        doc.confirm_currency_mismatch = True
        with self.assertRaises(UserError):
            doc.action_create_bill()
        doc.invoice_date = "2026-11-28"
        doc.action_create_bill()
        self.assertEqual(str(doc.bill_id.invoice_date), "2026-11-28")

    def test_context_key_cannot_forge_internal_write(self):
        """The one-bill guard checks env.su, not a context key: a
        client supplying the old internal key name via RPC context
        must still be refused (19.0.1.2.0)."""
        doc = self._extract_with(GROUND_TRUTH)
        user = self._guard_user()
        with self.assertRaises(UserError):
            doc.with_user(user).with_context(
                _esy_ocr_internal=True
            ).write({"state": "draft"})
        forged = (
            self.Doc.with_user(user)
            .with_context(_esy_ocr_internal=True)
            .create(
                {"file": PNG_1PX, "filename": "bill.png", "state": "done"}
            )
        )
        self.assertEqual(forged.state, "draft")
        self.assertFalse(forged.bill_id)

    def test_missing_date_blocks_until_entered(self):
        payload = dict(GROUND_TRUTH)
        payload["invoice_date"] = None
        doc = self._extract_with(payload)
        self.assertFalse(doc.invoice_date)
        self.assertFalse(doc.invoice_date_raw)
        for line in doc.line_ids:
            if not line.product_id:
                line.create_new_product = True
        doc.confirm_currency_mismatch = True
        with self.assertRaises(UserError):
            doc.action_create_bill()
        doc.invoice_date = "2026-11-28"
        doc.action_create_bill()
        self.assertEqual(str(doc.bill_id.invoice_date), "2026-11-28")

    def test_billing_user_full_flow_and_reextract(self):
        """The billing group (no admin) can extract, RE-extract (line
        unlink is scoped open for lines) and create the draft bill
        when everything is pre-matched."""
        billing_user = self.env["res.users"].create(
            {
                "name": "Billing OCR User",
                "login": "billing_ocr_user",
                "group_ids": [
                    (
                        6,
                        0,
                        [
                            self.env.ref("base.group_user").id,
                            self.env.ref("account.group_account_invoice").id,
                        ],
                    )
                ],
            }
        )
        DocUser = self.Doc.with_user(billing_user)
        with mock.patch.object(
            GeminiClient, "_post", return_value=fake_response(GROUND_TRUTH)
        ):
            doc = DocUser.create({"file": PNG_1PX, "filename": "bill.png"})
            doc.action_extract()
            self.assertEqual(doc.partner_id, self.vendor)
            # Re-extraction with existing lines: the B3 regression.
            doc.action_extract()
            self.assertEqual(doc.state, "extracted")
            self.assertEqual(len(doc.line_ids), 3)
        # Line 3 is unmatched; a billing user cannot create products
        # (core ACL) — match it manually to the rice product instead.
        doc.line_ids[2].product_id = self.product_rice
        doc.confirm_currency_mismatch = True
        doc.action_create_bill()
        self.assertEqual(doc.bill_id.state, "draft")
        self.assertAlmostEqual(doc.bill_id.amount_total, 1265.0, places=2)

    def test_no_key_is_a_clean_error_and_creates_nothing(self):
        self.Params.set_param("esy_ai_assistant.gemini_api_key", "")
        doc = self._make_doc()
        bills_before = self.env["account.move"].search_count(
            [("move_type", "=", "in_invoice")]
        )
        with self.assertRaises(UserError):
            doc.action_extract()
        self.assertEqual(doc.state, "draft")
        self.assertFalse(doc.bill_id)
        self.assertEqual(
            self.env["account.move"].search_count(
                [("move_type", "=", "in_invoice")]
            ),
            bills_before,
        )

    def test_provider_error_is_a_clean_error_and_creates_nothing(self):
        doc = self._make_doc()
        bills_before = self.env["account.move"].search_count(
            [("move_type", "=", "in_invoice")]
        )
        with mock.patch.object(
            GeminiClient,
            "_post",
            side_effect=GeminiError("خطأ تجريبي من المزود"),
        ):
            with self.assertRaises(UserError):
                doc.action_extract()
        self.assertEqual(doc.state, "draft")
        self.assertFalse(doc.bill_id)
        self.assertEqual(
            self.env["account.move"].search_count(
                [("move_type", "=", "in_invoice")]
            ),
            bills_before,
        )

    def test_non_accountant_is_acl_blocked(self):
        plain_user = self.env["res.users"].create(
            {
                "name": "Plain OCR User",
                "login": "plain_ocr_user",
                "group_ids": [(6, 0, [self.env.ref("base.group_user").id])],
            }
        )
        with self.assertRaises(AccessError):
            self.Doc.with_user(plain_user).create(
                {"file": PNG_1PX, "filename": "bill.png"}
            )
