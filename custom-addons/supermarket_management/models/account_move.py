# -*- coding: utf-8 -*-
from odoo import _, models
from odoo.exceptions import AccessError, ValidationError


class AccountMove(models.Model):
    _inherit = 'account.move'

    def _post(self, soft=True):
        """Credit-limit guard for customer invoices.

        The debt book always SHOWS the limit and the balance; the
        hard block applies only when the company enables
        ``supermarket_credit_enforce`` — then confirming an invoice
        that pushes the customer over their limit is refused.
        POS credit sales are covered by the same ledger the moment
        their invoice is posted.
        """
        for move in self:
            if (move.move_type == 'out_invoice'
                    and move.state == 'draft'
                    and move.company_id.supermarket_credit_enforce
                    and move.partner_id
                    and move.partner_id.supermarket_credit_limit > 0):
                partner = move.partner_id
                projected = (partner.supermarket_debt_balance
                             + move.amount_total)
                if projected > partner.supermarket_credit_limit:
                    raise ValidationError(_(
                        'Credit limit exceeded for %(name)s: the '
                        'current balance is %(balance)s and this '
                        'invoice (%(amount)s) would raise it over the '
                        'limit of %(limit)s. Collect part of the debt '
                        'first, or raise the limit on the customer '
                        'card.',
                        name=partner.name,
                        balance='{:,.2f}'.format(
                            partner.supermarket_debt_balance),
                        amount='{:,.2f}'.format(move.amount_total),
                        limit='{:,.2f}'.format(
                            partner.supermarket_credit_limit)))
        return super()._post(soft=soft)

    def action_supermarket_price_update(self):
        """Open the price-update wizard from this vendor bill."""
        self.ensure_one()
        if not self.env.user.has_group(
                'supermarket_management.group_supermarket_manager'):
            raise AccessError(_(
                'Only supermarket managers can update prices.'))
        if self.move_type != 'in_invoice':
            raise ValidationError(_(
                'Price updates start from a vendor bill.'))
        wizard = self.env['supermarket.price.update']._build_from_lines(
            self.invoice_line_ids, source_label=self.name)
        return wizard._open_action(_('Update Prices from Bill'))
