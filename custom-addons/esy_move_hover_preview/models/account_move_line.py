from odoo import fields, models


class AccountMoveLine(models.Model):
    _inherit = 'account.move.line'

    esy_entry_preview = fields.Char(
        string='Entry Preview',
        compute='_compute_esy_entry_preview',
        store=False,
        help='Hover to preview the full journal entry without leaving the entry screen.',
    )

    def _compute_esy_entry_preview(self):
        for line in self:
            line.esy_entry_preview = 'Preview'
