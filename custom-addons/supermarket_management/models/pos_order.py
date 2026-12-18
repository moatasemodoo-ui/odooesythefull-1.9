# -*- coding: utf-8 -*-
from urllib.parse import quote

from odoo import _, fields, models
from odoo.exceptions import UserError


class PosOrder(models.Model):
    _inherit = 'pos.order'

    def _supermarket_module_installed(self, name):
        return bool(self.env['ir.module.module'].sudo().search([
            ('name', '=', name), ('state', '=', 'installed')], limit=1))

    def _supermarket_receipt_text(self):
        self.ensure_one()
        currency = self.currency_id
        lines = [
            self.company_id.name or '',
            _('Receipt %(ref)s', ref=self.pos_reference or self.name),
            _('Date: %(date)s',
              date=fields.Datetime.to_string(self.date_order)),
        ]
        for line in self.lines:
            lines.append(_(
                '%(product)s x %(qty)s — %(amount)s %(currency)s',
                product=line.product_id.display_name,
                qty=line.qty,
                amount='{:,.2f}'.format(line.price_subtotal_incl),
                currency=currency.symbol if currency else ''))
        lines.append(_(
            'Total: %(amount)s %(currency)s',
            amount='{:,.2f}'.format(self.amount_total),
            currency=currency.symbol if currency else ''))
        return '\n'.join(lines)

    def action_supermarket_send_receipt_whatsapp(self):
        """Send this receipt by WhatsApp.

        When flousflow_whatsapp is installed, its own receipt wizard
        (paired number, conversation, invoice PDF) does the job —
        this button delegates to it. Otherwise it falls back to a
        wa.me link prefilled with a text receipt, which works with
        any WhatsApp on the cashier's phone or desktop.
        """
        self.ensure_one()
        if (self._supermarket_module_installed('flousflow_whatsapp')
                and hasattr(self, 'action_send_receipt_whatsapp')):
            return self.action_send_receipt_whatsapp()
        partner = self.partner_id
        digits = ''
        if partner:
            raw = partner.phone or ''
            digits = ''.join(ch for ch in raw if ch.isdigit())
            if digits.startswith('00'):
                digits = digits[2:]
            elif digits.startswith('0'):
                digits = '967' + digits[1:]
            elif len(digits) == 9:
                digits = '967' + digits
        if not digits:
            raise UserError(_(
                'This order has no customer with a phone number. '
                'Set a customer with a mobile number on the order '
                'first.'))
        url = 'https://wa.me/%s?text=%s' % (
            digits, quote(self._supermarket_receipt_text()))
        return {
            'type': 'ir.actions.act_url',
            'url': url,
            'target': 'new',
        }
