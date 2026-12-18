# -*- coding: utf-8 -*-
from odoo import fields, models


class AccountMoveClinicLink(models.Model):
    """Link accounting documents back to their clinic visit.

    Stage 3 (19.0.5.0.0): invoices and payments created by the
    clinic carry visit_id, which is what makes the clinic reports
    (daily collections per user, outstanding balances) read REAL
    accounting data instead of a shadow ledger.
    """

    _inherit = 'account.move'

    esy_clinic_visit_id = fields.Many2one(
        'esy.clinic.visit', string='زيارة العيادة',
        copy=False, index=True)


class AccountPaymentClinicLink(models.Model):
    _inherit = 'account.payment'

    esy_clinic_visit_id = fields.Many2one(
        'esy.clinic.visit', string='زيارة العيادة',
        copy=False, index=True)
