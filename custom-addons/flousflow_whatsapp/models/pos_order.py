from odoo import fields, models, _
from odoo.exceptions import AccessError, UserError

from odoo.addons.flousflow_whatsapp.models.number import normalize_phone


class PosOrder(models.Model):
    _inherit = "pos.order"

    def _whatsapp_customer_phone_choices(self):
        """WhatsApp numbers for this POS order's customer.

        Mirrors ``sale.order._whatsapp_customer_phone_choices``: the
        mobile typed on the POS order itself first, then the partner's
        (and commercial partner's) mobile / phone. ``mobile`` is only
        read when the installed POS build actually defines it.
        """
        self.ensure_one()
        choices = []
        seen = set()
        if "mobile" in self._fields and self.mobile:
            phone = normalize_phone(self.mobile)
            if phone:
                choices.append(
                    (phone, _("%(label)s: %(phone)s", label=_("Mobile"), phone=phone))
                )
                seen.add(phone)
        partners = self.partner_id | self.partner_id.commercial_partner_id
        for partner in partners:
            for field_name, label in (("mobile", _("Mobile")), ("phone", _("Phone"))):
                if field_name not in partner._fields:
                    continue
                phone = normalize_phone(partner[field_name])
                if phone and phone not in seen:
                    choices.append(
                        (phone, _("%(label)s: %(phone)s", label=label, phone=phone))
                    )
                    seen.add(phone)
        return choices

    def _whatsapp_available_numbers(self):
        self.ensure_one()
        numbers = self.env["flousflow.whatsapp.number"].search(
            [
                ("company_id", "=", self.company_id.id),
                ("state", "=", "connected"),
                ("allow_outbound", "=", True),
                ("active", "=", True),
            ]
        )
        return numbers.filtered(lambda number: number.user_can_access(self.env.user))

    def _whatsapp_receipt_text(self):
        """Plain-text receipt sent when the POS order has no posted invoice.

        Only POS fields verified against the Odoo POS model are used
        (``pos_reference`` / ``name``, ``date_order``, ``lines`` with
        ``product_id`` / ``qty`` / ``price_subtotal_incl``,
        ``amount_total``, ``currency_id``).
        """
        self.ensure_one()
        currency = (
            self.currency_id.symbol
            if "currency_id" in self._fields and self.currency_id
            else ""
        )
        lines = [
            _("Receipt %(ref)s", ref=self.pos_reference or self.name),
            _("Date: %(date)s", date=fields.Datetime.to_string(self.date_order)),
        ]
        for line in self.lines:
            lines.append(
                _(
                    "%(product)s x %(qty)s — %(amount)s %(currency)s",
                    product=line.product_id.display_name,
                    qty=line.qty,
                    amount=format(line.price_subtotal_incl, ".2f"),
                    currency=currency,
                )
            )
        lines.append(
            _(
                "Total: %(amount)s %(currency)s",
                amount=format(self.amount_total, ".2f"),
                currency=currency,
            )
        )
        return "\n".join(lines)

    def _whatsapp_receipt_ready(self):
        """Shared guards for sending a POS receipt by WhatsApp.

        Returns ``(numbers, phones)``: the connected WhatsApp numbers the
        current user may use for this company and the customer's WhatsApp
        phone choices. Raises ``AccessError`` for non-agents and
        ``UserError`` for an unpaid order, a customer without a phone, or
        no usable number. Used by the backend form button
        (``action_send_receipt_whatsapp``) and by the POS touchscreen
        (``action_send_receipt_whatsapp_pos``) so both enforce the same
        rules.
        """
        self.ensure_one()
        self.check_access("read")
        if not self.env.user.has_group("flousflow_whatsapp.group_whatsapp_agent"):
            raise AccessError(_("Only authorized WhatsApp agents can send receipts."))
        if self.state not in ("paid", "done", "invoiced"):
            raise UserError(
                _("Only paid or posted POS orders can be sent by WhatsApp.")
            )
        phones = self._whatsapp_customer_phone_choices()
        if not phones:
            raise UserError(
                _("Add a valid mobile or phone number to this customer first.")
            )
        numbers = self._whatsapp_available_numbers()
        if not numbers:
            raise UserError(
                _(
                    "You do not have access to a connected WhatsApp number "
                    "for this company."
                )
            )
        return numbers, phones

    def action_send_receipt_whatsapp(self):
        """Open the WhatsApp receipt wizard for this POS order.

        Backend (form-view) entry point. The live POS touchscreen uses
        ``action_send_receipt_whatsapp_pos`` instead: a touchscreen cannot
        open a backend form wizard, so that method sends directly.
        """
        self.ensure_one()
        self._whatsapp_receipt_ready()
        return {
            "type": "ir.actions.act_window",
            "name": _("Send Receipt by WhatsApp"),
            "res_model": "flousflow.whatsapp.pos.order.send.wizard",
            "view_mode": "form",
            "view_id": self.env.ref(
                "flousflow_whatsapp.view_whatsapp_pos_order_send_wizard_form"
            ).id,
            "target": "new",
            "context": {"default_pos_order_id": self.id},
        }

    def action_send_receipt_whatsapp_pos(self, pos_reference=None):
        """POS touchscreen entry point: send the receipt without a form.

        Called from the ReceiptScreen OWL patch
        (``static/src/pos/receipt_whatsapp.js``). ``self`` is the order
        resolved from the POS ``server_id``; when that id is not set yet
        (order not pushed), ``pos_reference`` resolves it instead.

        The send itself reuses the existing wizard
        (``flousflow.whatsapp.pos.order.send.wizard`` / ``action_send``),
        so the conversation lookup/creation, write lock, invoice PDF (for
        a posted invoice) or plain-text receipt, and
        ``flousflow.whatsapp.message.queue_outbound`` path are exactly the
        ones the backend button uses — no parallel send path exists. The
        wizard is created with ``default_pos_order_id`` in context so its
        dynamic phone selection validates.

        A touchscreen cannot choose between several numbers or several
        customer phones, so when more than one of either exists this
        returns ``{"ok": False, "error": ...}`` and the cashier is asked
        to send from the POS order form in the backend, where the wizard
        offers the choice. Returns ``{"ok": True, "phone": ...,
        "message": ...}`` on success; only permission problems raise.
        """
        order = self
        if not order and pos_reference:
            order = self.search([("pos_reference", "=", pos_reference)], limit=1)
        order.ensure_one()
        numbers, phones = order._whatsapp_receipt_ready()
        if len(numbers) != 1 or len(phones) != 1:
            return {
                "ok": False,
                "error": _(
                    "Multiple WhatsApp numbers or customer numbers are "
                    "available. Send the receipt from the POS order form "
                    "instead."
                ),
            }
        wizard = (
            self.env["flousflow.whatsapp.pos.order.send.wizard"]
            .with_context(default_pos_order_id=order.id)
            .create(
                {
                    "pos_order_id": order.id,
                    "number_id": numbers.id,
                    "customer_phone": phones[0][0],
                }
            )
        )
        result = wizard.action_send()
        message = (result.get("params") or {}).get("message", "")
        return {"ok": True, "phone": phones[0][0], "message": message}
