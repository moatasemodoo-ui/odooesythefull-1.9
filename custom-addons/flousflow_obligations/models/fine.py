from odoo import api, fields, models, _
from odoo.exceptions import UserError, ValidationError


class FlousFlowObligationFine(models.Model):
    _name = 'flousflow.obligation.fine'
    _description = 'Manual Obligation Fine'
    _inherit = ['mail.thread']
    _order = 'fine_date desc, id desc'
    _check_company_auto = True

    name = fields.Char(required=True, string='Fine Description')
    obligation_id = fields.Many2one('flousflow.obligation', required=True, ondelete='cascade', check_company=True)
    company_id = fields.Many2one(related='obligation_id.company_id', store=True, index=True)
    fine_date = fields.Date(required=True, default=fields.Date.today)
    amount = fields.Monetary(required=True)
    currency_id = fields.Many2one(related='obligation_id.currency_id', store=True)
    reason = fields.Text(required=True)
    authority_reference = fields.Char(string='Official Fine Reference')
    state = fields.Selection([('draft', 'Draft'), ('approved', 'Approved'), ('rejected', 'Rejected')],
                             default='draft', required=True, tracking=True)
    approved_by = fields.Many2one('res.users', readonly=True)
    approved_date = fields.Datetime(readonly=True)

    @api.constrains('amount')
    def _check_amount(self):
        for rec in self:
            if rec.amount <= 0:
                raise ValidationError(_('Fine amount must be greater than zero.'))

    def action_approve(self):
        if not self.env.user.has_group('flousflow_obligations.group_flousflow_obligation_manager'):
            raise UserError(_('Only an Obligations Manager can approve fines.'))
        for rec in self:
            if rec.state != 'draft':
                raise UserError(_('Only draft fines can be approved.'))
            rec.write({'state': 'approved', 'approved_by': self.env.user.id,
                       'approved_date': fields.Datetime.now()})
            rec.obligation_id.message_post(body=_('Fine approved: %(fine)s — %(amount)s %(currency)s.',
                fine=rec.name, amount=rec.amount, currency=rec.currency_id.name))

    def action_reject(self):
        if not self.env.user.has_group('flousflow_obligations.group_flousflow_obligation_manager'):
            raise UserError(_('Only an Obligations Manager can reject fines.'))
        self.write({'state': 'rejected'})
