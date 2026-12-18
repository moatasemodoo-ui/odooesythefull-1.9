# -*- coding: utf-8 -*-
"""Supplier-bill OCR: upload -> Gemini extraction -> human review ->
draft vendor bill.

Trust rules (the whole point of the module):

* Extraction NEVER creates anything in accounting. It fills this
  review record only.
* Vendor matching is exact VAT, then exact name. Product matching is
  exact barcode, then exact name. Anything else stays unmatched and
  the user must either pick a record or explicitly tick "create new".
* Bill creation is a separate, user-confirmed action. It creates a
  DRAFT ``account.move`` (in_invoice) only — there is no code path in
  this module that posts a move.
* Money figures travel verbatim: the bill lines carry exactly the
  quantity and unit price shown (and confirmed) on the review screen.
"""
import base64
import binascii
import json
import logging
import mimetypes

from odoo import _, api, fields, models
from odoo.exceptions import UserError

from odoo.addons.esy_ai_assistant.services.gemini_client import (
    DEFAULT_MODEL,
    GeminiError,
)

from ..services.invoice_extractor import SUPPORTED_MIME_TYPES, BillOcrExtractor

_logger = logging.getLogger(__name__)

TOTALS_TOLERANCE = 0.51
MAX_FILE_BYTES = 15 * 1024 * 1024  # Gemini inline limit is ~20 MB

# Fields only this module's own actions may write, and only under
# sudo(): they are the one-bill-per-document guarantee. The guard
# checks env.su — a client CANNOT forge the superuser flag through
# RPC context (unlike a context key, which the client supplies
# verbatim), so this is a real boundary, not obscurity.
_PROTECTED_FIELDS = {"state", "bill_id"}


def _to_float(value):
    """Coerce an extracted JSON value to float; None when impossible.

    Booleans are rejected explicitly: ``isinstance(True, int)`` is
    true in Python, and a JSON ``true`` must never become quantity or
    price 1.0 — a fabricated money figure.
    """
    if value is None or value == "" or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    try:
        return float(str(value).replace(",", "").strip())
    except (TypeError, ValueError):
        return None


def _to_str(value):
    """Coerce an extracted JSON value to a clean string ('' if absent)."""
    if value is None or isinstance(value, bool):
        return ""
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value).strip()


class EsyBillOcrDocument(models.Model):
    _name = "esy.bill.ocr.document"
    _description = "Supplier Bill OCR Document"
    _order = "id desc"

    name = fields.Char(
        string="Reference",
        compute="_compute_name",
        store=True,
    )
    company_id = fields.Many2one(
        "res.company",
        string="Company",
        required=True,
        default=lambda self: self.env.company,
    )
    state = fields.Selection(
        [
            ("draft", "To Extract"),
            ("extracted", "To Review"),
            ("done", "Bill Created"),
        ],
        string="Status",
        default="draft",
        required=True,
    )
    # -- source file ---------------------------------------------------
    file = fields.Binary(string="Bill File (photo or PDF)", required=True)
    filename = fields.Char(string="Filename")
    preview = fields.Binary(
        string="Preview",
        compute="_compute_preview",
        help="The source image, shown beside the extracted data.",
    )
    # -- extracted header ----------------------------------------------
    vendor_name = fields.Char(string="Vendor (as printed)")
    vendor_vat = fields.Char(string="Vendor VAT (as printed)")
    invoice_number = fields.Char(string="Bill Number (as printed)")
    invoice_date = fields.Date(string="Bill Date")
    currency_name = fields.Char(string="Currency (as printed)")
    subtotal_extracted = fields.Float(string="Subtotal (as printed)")
    tax_total_extracted = fields.Float(string="Tax (as printed)")
    total_extracted = fields.Float(string="Total (as printed)")
    raw_response = fields.Text(string="Raw Extraction (JSON)", readonly=True)
    # -- resolution ------------------------------------------------------
    partner_id = fields.Many2one(
        "res.partner",
        string="Vendor",
        help="The vendor this bill belongs to. Matched automatically by "
        "exact VAT or exact name; pick or create explicitly otherwise.",
    )
    partner_match = fields.Selection(
        [
            ("vat", "Matched by VAT"),
            ("name", "Matched by name"),
            ("manual", "Chosen manually"),
            ("none", "Not matched"),
        ],
        string="Vendor Match",
        default="none",
        readonly=True,
    )
    create_new_partner = fields.Boolean(
        string="Create a New Vendor",
        help="Only tick this if the vendor does not exist yet. A new "
        "vendor will be created from the printed name and VAT when "
        "you confirm — never automatically.",
    )
    line_ids = fields.One2many(
        "esy.bill.ocr.line", "document_id", string="Extracted Lines"
    )
    bill_id = fields.Many2one(
        "account.move",
        string="Created Draft Bill",
        readonly=True,
    )
    totals_match = fields.Boolean(
        string="Totals Reconcile",
        compute="_compute_totals_match",
        help="True when the lines plus their taxes add up to the total "
        "printed on the bill (within rounding).",
    )
    dropped_lines = fields.Integer(
        string="Dropped Lines",
        readonly=True,
        help="Lines the reader returned without a usable description, "
        "quantity or price. They are NOT on the review — creating the "
        "bill without them needs your explicit confirmation below.",
    )
    invoice_date_raw = fields.Char(
        string="Printed Date (unreadable)",
        readonly=True,
        help="The date text exactly as returned when it could not be "
        "parsed. Enter the bill date manually before confirming.",
    )
    confirm_totals_mismatch = fields.Boolean(
        string="Create Anyway — Totals Differ",
        help="Tick only if you verified the lines against the paper "
        "bill yourself: their sum differs from the printed total.",
    )
    confirm_incomplete_lines = fields.Boolean(
        string="Create Anyway — Lines Were Dropped",
        help="Tick only if you verified the review lines are the "
        "complete bill despite the dropped unreadable lines.",
    )
    confirm_currency_mismatch = fields.Boolean(
        string="Create Anyway — Currency Differs",
        help="The printed currency differs from the company currency. "
        "Ticking books the reviewed amounts AS-IS in the company "
        "currency — only do this if that is really what you want.",
    )

    # ------------------------------------------------------------------
    # One-bill guarantee: state / bill_id are module-internal
    # ------------------------------------------------------------------
    @api.model_create_multi
    def create(self, vals_list):
        if not self.env.su:
            for vals in vals_list:
                vals.pop("bill_id", None)
                if vals.get("state") not in (None, "draft"):
                    vals["state"] = "draft"
        return super().create(vals_list)

    def write(self, vals):
        if (_PROTECTED_FIELDS & set(vals)) and not self.env.su:
            raise UserError(
                _(
                    "The status and the created bill of an OCR document "
                    "are managed by the extraction/creation actions and "
                    "cannot be changed directly."
                )
            )
        company_changed = "company_id" in vals
        result = super().write(vals)
        if company_changed:
            # Taxes and automatic matches belong to the old company;
            # re-resolve them for the new one.
            for doc in self:
                if doc.state == "extracted":
                    doc._rematch_after_company_change()
        return result

    def _rematch_after_company_change(self):
        self.ensure_one()
        # Consent is company-specific (currency, totals after tax
        # re-matching): every confirm tick is re-earned, never carried.
        self.write(
            {
                "confirm_totals_mismatch": False,
                "confirm_incomplete_lines": False,
                "confirm_currency_mismatch": False,
            }
        )
        if self.partner_match in ("vat", "name"):
            self._run_matching()
            return
        # Manual selections survive ONLY if they are valid in the new
        # company (shared, or owned by it) — never carried across.
        if (
            self.partner_id
            and self.partner_id.company_id
            and self.partner_id.company_id != self.company_id
        ):
            self.write({"partner_id": False, "partner_match": "none"})
        for line in self.line_ids:
            if (
                line.product_id
                and line.product_id.company_id
                and line.product_id.company_id != self.company_id
            ):
                line.write({"product_id": False, "product_match": "none"})
            line._match_tax()

    # ------------------------------------------------------------------
    @api.depends("invoice_number", "vendor_name")
    def _compute_name(self):
        for doc in self:
            doc.name = doc.invoice_number or doc.vendor_name or _(
                "Bill OCR #%s"
            ) % (doc.id or "")

    @api.depends("file")
    def _compute_preview(self):
        for doc in self:
            doc.preview = doc.file

    @api.depends(
        "line_ids.quantity",
        "line_ids.price_unit",
        "line_ids.tax_id",
        "total_extracted",
    )
    def _compute_totals_match(self):
        for doc in self:
            if not doc.line_ids or not doc.total_extracted:
                doc.totals_match = False
                continue
            total = 0.0
            for line in doc.line_ids:
                base = (line.quantity or 0.0) * (line.price_unit or 0.0)
                tax_amount = 0.0
                if line.tax_id and line.tax_id.amount_type == "percent":
                    tax_amount = base * (line.tax_id.amount or 0.0) / 100.0
                total += base + tax_amount
            doc.totals_match = abs(total - doc.total_extracted) <= TOTALS_TOLERANCE

    # ------------------------------------------------------------------
    # Extraction
    # ------------------------------------------------------------------
    def _mime_type(self):
        self.ensure_one()
        if self.filename:
            guessed, _enc = mimetypes.guess_type(self.filename)
            if guessed:
                return guessed
        return "application/octet-stream"

    @staticmethod
    def _sniff_mime(raw):
        """Detect the real type from the file's magic bytes — the
        filename is user input and is never trusted."""
        if raw.startswith(b"\x89PNG\r\n\x1a\n"):
            return "image/png"
        if raw.startswith(b"\xff\xd8\xff"):
            return "image/jpeg"
        if raw.startswith(b"%PDF"):
            return "application/pdf"
        if raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
            return "image/webp"
        return None

    def _decoded_file(self):
        """Return (raw_bytes, base64_str) of the uploaded file."""
        self.ensure_one()
        b64 = self.file
        if isinstance(b64, bytes):
            b64 = b64.decode("ascii")
        try:
            raw = base64.b64decode(b64, validate=True)
        except (binascii.Error, ValueError):
            raw = base64.b64decode(b64)
        return raw, b64

    def action_extract(self):
        self.ensure_one()
        if self.state == "done":
            raise UserError(_("This document already produced a bill."))
        if not self.file:
            raise UserError(_("Upload the bill photo or PDF first."))
        raw, file_b64 = self._decoded_file()
        if len(raw) > MAX_FILE_BYTES:
            raise UserError(
                _(
                    "The file is too large (%s MB). The limit is %s MB — "
                    "photograph the bill again at a lower resolution or "
                    "split the PDF."
                )
                % (round(len(raw) / (1024 * 1024), 1), MAX_FILE_BYTES // (1024 * 1024))
            )
        mime_type = self._sniff_mime(raw)
        if mime_type is None:
            raise UserError(
                _(
                    "The file content is not a recognisable PNG/JPEG/WebP "
                    "photo or PDF, whatever its name says. Upload the "
                    "bill in one of those formats."
                )
            )
        params = self.env["ir.config_parameter"].sudo()
        api_key = (params.get_param("esy_ai_assistant.gemini_api_key") or "").strip()
        if not api_key:
            raise UserError(
                _(
                    "No Gemini API key is configured. Set it first in the "
                    "AI Assistant settings (the same key the assistant "
                    "uses), then try again."
                )
            )
        model = (
            params.get_param("esy_ai_assistant.gemini_model") or DEFAULT_MODEL
        ).strip()
        extractor = BillOcrExtractor(api_key=api_key, model=model, timeout=120)
        try:
            data = extractor.extract_invoice(file_b64, mime_type)
        except GeminiError as exc:
            _logger.warning("ESY Bill OCR: extraction failed: %s", exc)
            raise UserError(str(exc)) from exc
        self._apply_extraction(data)
        return {
            "type": "ir.actions.act_window",
            "res_model": self._name,
            "res_id": self.id,
            "view_mode": "form",
            "target": "current",
        }

    def _apply_extraction(self, data):
        self.ensure_one()
        invoice_date = None
        invoice_date_raw = False
        raw_date = _to_str(data.get("invoice_date"))
        if raw_date:
            try:
                invoice_date = fields.Date.from_string(raw_date[:10])
            except ValueError:
                invoice_date_raw = raw_date
        self.line_ids.unlink()
        line_vals = []
        dropped = 0
        for raw_line in data.get("lines") or []:
            if not isinstance(raw_line, dict):
                dropped += 1
                continue
            description = _to_str(raw_line.get("description"))
            quantity = _to_float(raw_line.get("quantity"))
            price_unit = _to_float(raw_line.get("unit_price"))
            if not description or quantity is None or price_unit is None:
                dropped += 1
                continue
            line_vals.append(
                {
                    "name": description,
                    "barcode": _to_str(raw_line.get("barcode")) or False,
                    "quantity": quantity,
                    "price_unit": price_unit,
                    "tax_rate": _to_float(raw_line.get("tax_rate")),
                    "line_total_extracted": _to_float(raw_line.get("line_total")),
                    "uncertain": bool(raw_line.get("uncertain")),
                }
            )
        # A fresh extraction is a fresh review: every consent tick and
        # every resolution from the previous read is reset, so nothing
        # the user ticked for the OLD content can leak onto the NEW
        # content (review blocker B1).
        self.write(
            {
                "vendor_name": _to_str(data.get("vendor_name")) or False,
                "vendor_vat": _to_str(data.get("vendor_vat")) or False,
                "invoice_number": _to_str(data.get("invoice_number")) or False,
                "invoice_date": invoice_date,
                "invoice_date_raw": invoice_date_raw,
                "currency_name": _to_str(data.get("currency")) or False,
                "subtotal_extracted": _to_float(data.get("subtotal")) or 0.0,
                "tax_total_extracted": _to_float(data.get("tax_total")) or 0.0,
                "total_extracted": _to_float(data.get("total")) or 0.0,
                "raw_response": json.dumps(data, ensure_ascii=False, indent=1),
                "dropped_lines": dropped,
                "create_new_partner": False,
                "confirm_totals_mismatch": False,
                "confirm_incomplete_lines": False,
                "confirm_currency_mismatch": False,
                "line_ids": [(0, 0, vals) for vals in line_vals],
            }
        )
        # The status itself is module-internal (see the create/write
        # guards): it moves only here, under sudo.
        self.sudo().write({"state": "extracted"})
        self._run_matching()

    # ------------------------------------------------------------------
    # Matching (exact only — never a guess)
    # ------------------------------------------------------------------
    def _run_matching(self):
        self.ensure_one()
        Partner = self.env["res.partner"]
        # Company scope: the document's own company, plus shared
        # (company-less) records — never another company's records.
        company_domain = [
            "|",
            ("company_id", "=", self.company_id.id),
            ("company_id", "=", False),
        ]
        partner = Partner
        match = "none"
        if self.vendor_vat:
            found = Partner.search(
                [("vat", "=", self.vendor_vat.strip())] + company_domain
            )
            if len(found) == 1:
                partner, match = found, "vat"
        if not partner and self.vendor_name:
            found = Partner.search(
                [("name", "=ilike", self.vendor_name.strip())] + company_domain
            )
            exact = found.filtered(
                lambda p: (p.name or "").strip().lower()
                == self.vendor_name.strip().lower()
            )
            if len(exact) == 1:
                partner, match = exact, "name"
        if partner:
            self.write({"partner_id": partner.id, "partner_match": match})
        else:
            self.write({"partner_id": False, "partner_match": "none"})
        for line in self.line_ids:
            line._match_product_and_tax()

    @api.onchange("partner_id")
    def _onchange_partner_id(self):
        for doc in self:
            if doc.partner_id and doc.partner_match in ("none", False):
                doc.partner_match = "manual"

    def action_open_bill(self):
        self.ensure_one()
        if not self.bill_id:
            return False
        return {
            "type": "ir.actions.act_window",
            "res_model": "account.move",
            "res_id": self.bill_id.id,
            "view_mode": "form",
            "target": "current",
        }

    # ------------------------------------------------------------------
    # Bill creation (draft only — the module has no posting path)
    # ------------------------------------------------------------------
    def action_create_bill(self):
        self.ensure_one()
        # One-bill guarantee under concurrency: lock the document row
        # for the rest of this transaction, then re-read the guard
        # fields from the locked row — a parallel request waits here
        # and then sees state='done' instead of creating a second bill.
        # Flush first: a raw SELECT does not see this transaction's
        # still-cached ORM writes (extraction may have happened in the
        # same request).
        self.flush_recordset(["state", "bill_id"])
        self.env.cr.execute(
            "SELECT state, bill_id FROM esy_bill_ocr_document "
            "WHERE id = %s FOR UPDATE",
            (self.id,),
        )
        locked_row = self.env.cr.fetchone()
        if not locked_row:
            raise UserError(_("This document no longer exists."))
        locked_state, locked_bill = locked_row
        self.invalidate_recordset(["state", "bill_id"])
        if locked_state != "extracted" or locked_bill:
            raise UserError(
                _(
                    "This document is not waiting for bill creation "
                    "(anymore). Reload the page — a bill may already "
                    "have been created from it."
                )
            )
        if not self.line_ids:
            raise UserError(_("There are no lines to bill."))
        if not self.invoice_date:
            # No silent "today": a bill is dated what the paper says,
            # or what the user types after seeing it was not read.
            if self.invoice_date_raw:
                raise UserError(
                    _(
                        "The printed date «%s» could not be read. Enter "
                        "the bill date manually before confirming."
                    )
                    % self.invoice_date_raw
                )
            raise UserError(
                _(
                    "No bill date was read from the document. Enter the "
                    "bill date manually before confirming — it is never "
                    "defaulted to today."
                )
            )
        if self.dropped_lines and not self.confirm_incomplete_lines:
            raise UserError(
                _(
                    "%s extracted line(s) were unreadable and are NOT on "
                    "this review. Verify the paper bill, and tick "
                    "«Create Anyway — Lines Were Dropped» only if the "
                    "lines shown are the complete bill."
                )
                % self.dropped_lines
            )
        if (
            self.total_extracted
            and not self.totals_match
            and not self.confirm_totals_mismatch
        ):
            raise UserError(
                _(
                    "The reviewed lines do not add up to the printed "
                    "total. Correct the lines, or tick «Create Anyway "
                    "— Totals Differ» only if you verified them against "
                    "the paper bill yourself."
                )
            )
        printed_currency = False
        if self.currency_name:
            # active_test=False: a printed currency (e.g. YER) is a
            # real currency even when it is not activated in this
            # database — the mismatch check must still see it.
            printed_currency = (
                self.env["res.currency"]
                .with_context(active_test=False)
                .search(
                    [("name", "=ilike", self.currency_name.strip())], limit=1
                )
            )
        if (
            printed_currency
            and printed_currency != self.company_id.currency_id
            and not self.confirm_currency_mismatch
        ):
            raise UserError(
                _(
                    "The bill is printed in %s but the company currency "
                    "is %s. Creating now would book the amounts AS-IS "
                    "in %s. If that is not what you want, stop here; if "
                    "it is, tick «Create Anyway — Currency Differs»."
                )
                % (
                    printed_currency.name,
                    self.company_id.currency_id.name,
                    self.company_id.currency_id.name,
                )
            )
        partner = self.partner_id
        if not partner and not self.create_new_partner:
            raise UserError(
                _(
                    "Choose the vendor, or tick «Create a New Vendor» if "
                    "this vendor does not exist yet. The vendor is never "
                    "guessed."
                )
            )
        for line in self.line_ids:
            if not line.product_id and not line.create_new_product:
                raise UserError(
                    _(
                        "Line «%s» has no product. Pick its product, or "
                        "tick «Create a New Product» on that line — "
                        "products are never created silently."
                    )
                    % line.name
                )
            if (line.quantity or 0.0) <= 0:
                raise UserError(
                    _("Line «%s» has no valid quantity.") % line.name
                )
            if (line.price_unit or 0.0) < 0:
                raise UserError(
                    _(
                        "Line «%s» has a negative price. Correct it "
                        "against the paper bill before confirming."
                    )
                    % line.name
                )
            if line.tax_rate and not line.tax_id:
                raise UserError(
                    _(
                        "Line «%s» carries a %s%% tax but no purchase tax "
                        "is selected for it. Pick the matching tax on the "
                        "line (create it in Accounting settings if it "
                        "does not exist), or clear the rate if the bill "
                        "has no tax."
                    )
                    % (line.name, line.tax_rate)
                )
            if line.tax_rate and line.tax_id:
                if line.tax_id.amount_type != "percent" or abs(
                    (line.tax_id.amount or 0.0) - line.tax_rate
                ) > 0.01:
                    raise UserError(
                        _(
                            "Line «%s» is printed with a %s%% tax but "
                            "the selected tax is %s. Pick the tax that "
                            "matches the printed rate — the figures on "
                            "the bill must be the figures you reviewed."
                        )
                        % (
                            line.name,
                            line.tax_rate,
                            line.tax_id.display_name,
                        )
                    )
        if not partner:
            partner = self.env["res.partner"].create(
                {
                    "name": self.vendor_name or _("New Vendor"),
                    "vat": self.vendor_vat or False,
                    "supplier_rank": 1,
                    "company_type": "company",
                    "company_id": self.company_id.id,
                }
            )
            self.write(
                {"partner_id": partner.id, "partner_match": "manual"}
            )
        line_commands = []
        for line in self.line_ids:
            product = line.product_id
            if not product:
                product = self.env["product.product"].create(
                    {
                        "name": line.name,
                        "barcode": line.barcode or False,
                        # Odoo 19: stockable goods are type 'consu'
                        # with is_storable (the old 'product' type is
                        # gone).
                        "type": "consu",
                        "is_storable": True,
                        "purchase_ok": True,
                        "standard_price": line.price_unit,
                        "company_id": self.company_id.id,
                    }
                )
                line.product_id = product
            vals = {
                "product_id": product.id,
                "name": line.name,
                "quantity": line.quantity,
                "price_unit": line.price_unit,
            }
            if line.tax_id:
                vals["tax_ids"] = [(6, 0, [line.tax_id.id])]
            line_commands.append((0, 0, vals))
        move = self.env["account.move"].create(
            {
                "move_type": "in_invoice",
                "partner_id": partner.id,
                "company_id": self.company_id.id,
                "invoice_date": self.invoice_date,
                "ref": self.invoice_number or False,
                "invoice_line_ids": line_commands,
            }
        )
        if self.file:
            raw, _b64 = self._decoded_file()
            self.env["ir.attachment"].create(
                {
                    "name": self.filename or _("supplier-bill"),
                    "type": "binary",
                    "datas": self.file,
                    "res_model": "account.move",
                    "res_id": move.id,
                    "mimetype": self._sniff_mime(raw) or self._mime_type(),
                }
            )
        self.sudo().write({"bill_id": move.id, "state": "done"})
        return {
            "type": "ir.actions.act_window",
            "res_model": "account.move",
            "res_id": move.id,
            "view_mode": "form",
            "target": "current",
        }


class EsyBillOcrLine(models.Model):
    _name = "esy.bill.ocr.line"
    _description = "Supplier Bill OCR Line"

    document_id = fields.Many2one(
        "esy.bill.ocr.document",
        string="Document",
        required=True,
        ondelete="cascade",
    )
    company_id = fields.Many2one(
        related="document_id.company_id", store=True, string="Company"
    )
    name = fields.Char(string="Description (as printed)", required=True)
    barcode = fields.Char(string="Barcode (as printed)")
    quantity = fields.Float(string="Quantity", digits="Product Unit")
    price_unit = fields.Float(string="Unit Price", digits="Product Price")
    tax_rate = fields.Float(
        string="Tax Rate % (as printed)",
        help="The tax rate printed for this line, if any.",
    )
    tax_id = fields.Many2one(
        "account.tax",
        string="Purchase Tax",
        domain="[('type_tax_use', '=', 'purchase'), "
        "('company_id', '=', company_id)]",
        help="Auto-matched from the printed rate when a purchase tax "
        "with the same rate exists; pick it manually otherwise.",
    )
    line_total_extracted = fields.Float(string="Line Total (as printed)")
    uncertain = fields.Boolean(
        string="Needs Check",
        help="The reader flagged this line as not fully clear in the "
        "image — verify it against the source before confirming.",
    )
    product_id = fields.Many2one(
        "product.product",
        string="Product",
        domain=[("purchase_ok", "=", True)],
    )
    product_match = fields.Selection(
        [
            ("barcode", "Matched by barcode"),
            ("name", "Matched by name"),
            ("manual", "Chosen manually"),
            ("none", "Not matched"),
        ],
        string="Product Match",
        default="none",
        readonly=True,
    )
    create_new_product = fields.Boolean(
        string="Create a New Product",
        help="Only tick this if the product does not exist yet. It "
        "will be created from the printed name and barcode when you "
        "confirm — never automatically.",
    )

    def _match_product_and_tax(self):
        for line in self:
            line._match_product()
            line._match_tax()

    def _match_product(self):
        Product = self.env["product.product"]
        for line in self:
            # Company scope: the document's company plus shared
            # (company-less) products — never another company's.
            company_domain = [
                "|",
                ("company_id", "=", line.company_id.id),
                ("company_id", "=", False),
            ]
            product = Product
            match = "none"
            if line.barcode:
                found = Product.search(
                    [("barcode", "=", line.barcode.strip())] + company_domain
                )
                if len(found) == 1:
                    product, match = found, "barcode"
            if not product and line.name:
                found = Product.search(
                    [("name", "=ilike", line.name.strip())] + company_domain
                )
                exact = found.filtered(
                    lambda p: (p.name or "").strip().lower()
                    == line.name.strip().lower()
                )
                if len(exact) == 1:
                    product, match = exact, "name"
            if product:
                line.write(
                    {"product_id": product.id, "product_match": match}
                )
            else:
                line.write({"product_id": False, "product_match": "none"})

    def _match_tax(self):
        Tax = self.env["account.tax"]
        for line in self:
            if not line.tax_rate:
                line.write({"tax_id": False})
                continue
            taxes = Tax.search(
                [
                    ("type_tax_use", "=", "purchase"),
                    ("amount_type", "=", "percent"),
                    ("amount", "=", line.tax_rate),
                    ("company_id", "=", line.company_id.id),
                ]
            )
            tax = taxes[:1]
            # Prefer a price-EXCLUDED tax among same-rate candidates:
            # printed unit prices on supplier bills are normally
            # tax-exclusive, and a price-included pick would silently
            # change the bill's figures.
            if "price_include" in Tax._fields:
                excluded = taxes.filtered(lambda t: not t.price_include)
                if excluded:
                    tax = excluded[:1]
            line.write({"tax_id": tax.id if tax else False})

    @api.onchange("product_id")
    def _onchange_product_id(self):
        for line in self:
            if line.product_id and line.product_match in ("none", False):
                line.product_match = "manual"
