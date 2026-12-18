# Internal WhatsApp template engine (Phase 5).
#
# Adapted from the ``whatsapp.template`` / ``whatsapp.template.rule``
# models of the ``whatsapp_connector`` addon (LGPL-3, same licence as
# this module). The originals are NOT deleted from whatsapp_connector:
# they stay there as reference. This engine is the one Odoo.Esy uses.
#
# Differences from the source, by design:
# - Model names are ``flousflow.whatsapp.template`` (not
#   ``whatsapp.template``) so both addons can be installed side by side
#   without a registry collision while the migration is in progress.
# - No Meta Graph API calls (submit / sync / media upload). Those stay
#   in whatsapp_connector as reference. This engine stores the template
#   content locally and sends it through the Baileys connector outbox
#   (message_type "template", body already rendered); the connector is
#   what talks to WhatsApp. Meta Cloud API template sending is a
#   Phase 6 follow-up for flousflow_whatsapp_meta.
# - The 24-hour customer-service window is enforced here: a template
#   message may be queued outside the window, a free-form message may
#   not (see flousflow.whatsapp.message.queue_outbound).
#
# The shared-data rule (owner brief 1) is honoured: a template rule
# binds ANY business model (sale.order, account.move, crm.lead, ...) to
# a template and optionally to a PDF report (quotation, statement),
# so the inbox sends the same partner / quotation / statement records
# that Sales and Accounting already use — never a separate copy.

import base64
import re
import uuid

from odoo import api, fields, models, _
from odoo.exceptions import UserError, ValidationError


class FlousflowWhatsappTemplate(models.Model):
    _name = "flousflow.whatsapp.template"
    _description = "FlousFlow WhatsApp Message Template"
    _order = "name, language"

    name = fields.Char(required=True, index=True)
    language = fields.Char(required=True, default="en_US")
    category = fields.Selection(
        [
            ("UTILITY", "Utility"),
            ("MARKETING", "Marketing"),
            ("AUTHENTICATION", "Authentication"),
        ],
        default="UTILITY",
    )
    status = fields.Selection(
        [
            ("DRAFT", "Draft"),
            ("APPROVED", "Approved"),
            ("PENDING", "Pending"),
            ("IN_APPEAL", "In Appeal"),
            ("REJECTED", "Rejected"),
            ("PAUSED", "Paused"),
            ("DISABLED", "Disabled"),
            ("PENDING_DELETION", "Pending Deletion"),
            ("DELETED", "Deleted"),
            ("LIMIT_EXCEEDED", "Limit Exceeded"),
            ("ARCHIVED", "Archived"),
            ("UNKNOWN", "Unknown"),
        ],
        default="DRAFT",
        required=True,
    )
    body_text = fields.Text()
    body_examples = fields.Text(
        help="One sample value per line for each numbered variable, in order."
    )
    header_format = fields.Selection(
        [("NONE", "No header"), ("DOCUMENT", "PDF document")],
        default="NONE",
        required=True,
    )
    header_pdf = fields.Binary(string="PDF Attachment", attachment=True)
    header_pdf_filename = fields.Char(string="PDF Filename")
    active = fields.Boolean(default=True)

    _name_language_unique = models.Constraint(
        'unique(name, language)',
        'A template with this name and language already exists.',
    )

    def write(self, values):
        editable_fields = {
            "name",
            "language",
            "category",
            "body_text",
            "body_examples",
            "header_format",
            "header_pdf",
            "header_pdf_filename",
        }
        if editable_fields.intersection(values):
            values = dict(values, status="DRAFT")
        return super().write(values)

    def _variable_numbers(self):
        self.ensure_one()
        numbers = sorted(
            {int(number) for number in re.findall(r"\{\{\s*(\d+)\s*\}\}", self.body_text or "")}
        )
        if numbers and numbers != list(range(1, len(numbers) + 1)):
            raise UserError(_("Template variables must be numbered consecutively from {{1}}."))
        return numbers

    def _check_examples(self):
        self.ensure_one()
        numbers = self._variable_numbers()
        examples = [
            line.strip() for line in (self.body_examples or "").splitlines() if line.strip()
        ]
        if numbers and len(examples) != len(numbers):
            raise UserError(_("Add one sample value for every numbered variable."))
        return examples

    def render_body(self, values):
        """Render the template body with a list of values (one per {{n}})."""
        self.ensure_one()
        numbers = self._variable_numbers()
        values = list(values or [])
        if len(values) != len(numbers):
            raise UserError(
                _("This template needs %s value(s), got %s.", len(numbers), len(values))
            )
        body = self.body_text or ""
        for number, value in zip(numbers, values):
            body = re.sub(
                r"\{\{\s*%s\s*\}\}" % number,
                str(value if value is not None else ""),
                body,
            )
        return body

    def _pdf_bytes(self):
        self.ensure_one()
        if not self.header_pdf:
            raise UserError(_("Attach a PDF file to this document-header template."))
        try:
            content = base64.b64decode(self.header_pdf)
        except (ValueError, TypeError):
            raise UserError(_("The attached PDF file could not be read."))
        if not content.startswith(b"%PDF-"):
            raise UserError(_("Only valid PDF files can be attached to a template."))
        if len(content) > 100 * 1024 * 1024:
            raise UserError(_("The PDF file cannot exceed 100 MB."))
        return content

    def _header_attachment(self):
        """Build the document-header PDF attachment, if the template has one."""
        self.ensure_one()
        if self.header_format != "DOCUMENT":
            return False
        content = self._pdf_bytes()
        return self.env["ir.attachment"].sudo().create(
            {
                "name": self.header_pdf_filename or (self.name + ".pdf"),
                "datas": base64.b64encode(content),
                "mimetype": "application/pdf",
                "res_model": "flousflow.whatsapp.message",
            }
        )

    def send_to_conversation(self, conversation, values=None, attachment=False):
        """Queue an approved template message for a conversation.

        This is the ONLY supported way to message a customer outside
        the 24-hour customer-service window: the template is approved,
        the body is rendered here, and the outbox carries
        message_type "template" so the connector (and any audit) can
        tell it apart from a free-form reply. The conversation must
        not be terminal (closed / spam / blocked).
        """
        self.ensure_one()
        if self.status != "APPROVED":
            raise UserError(_("Only an approved WhatsApp template can be sent."))
        if conversation.state in ("closed", "spam", "blocked"):
            raise ValidationError(_("This WhatsApp conversation is closed."))
        body = self.render_body(values)
        if not attachment:
            attachment = self._header_attachment()
        message = self.env["flousflow.whatsapp.message"].sudo().create(
            {
                "conversation_id": conversation.id,
                "direction": "outbound",
                "source": "odoo",
                "message_type": "template",
                "body": body,
                "attachment_id": attachment.id if attachment else False,
                "template_id": self.id,
                "client_idempotency_key": "template-%s" % uuid.uuid4().hex,
                "author_user_id": self.env.user.id,
                "state": "queued",
                "next_attempt_at": fields.Datetime.now(),
            }
        )
        if attachment:
            attachment.sudo().write({"res_id": message.id})
        conversation._notify_realtime("message", message)
        return message


class FlousflowWhatsappTemplateRule(models.Model):
    _name = "flousflow.whatsapp.template.rule"
    _description = "FlousFlow WhatsApp Template Rule"
    _order = "model_id"

    name = fields.Char(compute="_compute_name", store=True)
    model_id = fields.Many2one(
        "ir.model",
        string="Business Model",
        required=True,
        ondelete="cascade",
        domain=[("transient", "=", False)],
    )
    model_name = fields.Char(related="model_id.model", store=True, readonly=True)
    template_id = fields.Many2one(
        "flousflow.whatsapp.template",
        string="Approved WhatsApp Template",
        required=True,
        domain=[("status", "=", "APPROVED")],
    )
    report_id = fields.Many2one("ir.actions.report", string="PDF Report")
    report_record_path = fields.Char(
        string="Report Record Path",
        help="Optional relation path when the report uses another model. Example on a sales order: invoice_ids.",
    )
    mapping_line_ids = fields.One2many(
        "flousflow.whatsapp.template.rule.line", "rule_id", string="Automatic Values"
    )
    active = fields.Boolean(default=True)

    _model_rule_unique = models.Constraint(
        'unique(model_id)',
        'Only one WhatsApp template rule is allowed per business model.',
    )

    @api.depends("model_id.name", "template_id.name")
    def _compute_name(self):
        for rule in self:
            rule.name = "%s — %s" % (rule.model_id.name or "", rule.template_id.name or "")

    @api.constrains("template_id", "report_id", "model_id", "report_record_path")
    def _check_pdf_report_header(self):
        for rule in self:
            if rule.report_id and rule.template_id.header_format != "DOCUMENT":
                raise UserError(
                    _(
                        "Choose a WhatsApp template with a PDF document header "
                        "when a PDF report is configured."
                    )
                )
            if rule.report_id and rule.report_id.model != rule.model_name and not rule.report_record_path:
                raise UserError(
                    _("Set a report record path when the PDF report uses a different model.")
                )

    def _value_for_path(self, record, path):
        """Resolve one dotted field path on a record to display text."""
        self.ensure_one()
        value = record
        field = False
        field_owner = False
        for part in (path or "").split("."):
            if getattr(value, "_name", False) and len(value) > 1:
                field = value._fields.get(part)
                if not field:
                    raise UserError(_("The mapped field path is invalid: %s") % path)
                field_owner = value[:1]
                mapped_values = value.mapped(part)
                value = sum(mapped_values) if field.type == "monetary" else mapped_values
                continue
            if not part or not getattr(value, "_name", False) or part not in value._fields:
                raise UserError(_("The mapped field path is invalid: %s") % path)
            field_owner = value
            field = value._fields[part]
            value = value[part]
            if value is False or value is None or (getattr(value, "_name", False) and not value):
                return ""
        if field and field.type == "monetary":
            currency = (
                field_owner[field.currency_field]
                if field.currency_field in field_owner._fields
                else False
            )
            if currency:
                amount = format(value, ",.%sf" % currency.decimal_places)
                if currency.position == "before":
                    return "%s%s" % (currency.symbol, amount)
                return "%s %s" % (amount, currency.symbol)
        if getattr(value, "_name", False) and len(value) > 1:
            return ", ".join(value.mapped("display_name"))
        if isinstance(value, (list, tuple)):
            return ", ".join(str(item) for item in value)
        if hasattr(value, "display_name"):
            return value.display_name
        return str(value)

    def values_for_record(self, record):
        self.ensure_one()
        if record._name != self.model_name:
            raise UserError(_("This WhatsApp rule is configured for a different business model."))
        numbers = self.template_id._variable_numbers()
        mapping = {line.variable_number: line.field_path for line in self.mapping_line_ids}
        missing = [number for number in numbers if not mapping.get(number)]
        if missing:
            raise UserError(_("Map every template variable in the WhatsApp Template Rules setup."))
        return [self._value_for_path(record, mapping[number]) for number in numbers]

    def _report_attachment(self, record):
        """Render the rule's PDF report for a record (quotation, statement...)."""
        self.ensure_one()
        if not self.report_id:
            return False
        target = record
        if self.report_id.model != record._name:
            if not self.report_record_path:
                raise UserError(_("The PDF report record could not be resolved."))
            # mapped() returns the related recordset (unlike
            # _value_for_path, which renders display text).
            target = record.mapped(self.report_record_path)[:1]
            if not target:
                raise UserError(_("The PDF report record could not be resolved."))
        rendered, _format = self.report_id._render_qweb_pdf([target.id])
        return self.env["ir.attachment"].sudo().create(
            {
                "name": "%s.pdf" % (target.display_name or self.template_id.name),
                "datas": base64.b64encode(rendered),
                "mimetype": "application/pdf",
                "res_model": "flousflow.whatsapp.message",
            }
        )

    def send_for_record(self, record, conversation):
        """Send this rule's template for a business record.

        Values come from the mapped fields of the SAME record Sales /
        Accounting already use, and the PDF (when configured) is the
        report rendered for that record — quotation PDF, statement PDF,
        or invoice PDF — not a detached copy.
        """
        self.ensure_one()
        values = self.values_for_record(record)
        attachment = self._report_attachment(record)
        return self.template_id.send_to_conversation(
            conversation, values=values, attachment=attachment
        )


class FlousflowWhatsappTemplateRuleLine(models.Model):
    _name = "flousflow.whatsapp.template.rule.line"
    _description = "FlousFlow WhatsApp Template Variable Mapping"
    _order = "variable_number, id"

    rule_id = fields.Many2one(
        "flousflow.whatsapp.template.rule", required=True, ondelete="cascade"
    )
    variable_number = fields.Integer(string="Template Variable", required=True, default=1)
    field_path = fields.Char(
        string="Odoo Field Path",
        required=True,
        help="For example: name, partner_id.name, amount_total, or amount_residual.",
    )
    _variable_rule_unique = models.Constraint(
        'unique(rule_id, variable_number)',
        'Each template variable can only be mapped once.',
    )
