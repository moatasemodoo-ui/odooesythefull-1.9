# -*- coding: utf-8 -*-
"""Gate ``account.payment.action_post`` behind the approval chain."""
from odoo import models


class AccountPayment(models.Model):
    _name = "account.payment"
    _inherit = ["account.payment", "esy.approval.mixin"]

    _esy_approval_scope = "account_payment"

    def _esy_approval_amount(self):
        self.ensure_one()
        return self.amount

    def action_post(self):
        for payment in self:
            payment._esy_check_approval()
        return super().action_post()
