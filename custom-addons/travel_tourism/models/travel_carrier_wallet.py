from odoo import api, fields, models, _
from odoo.exceptions import UserError, ValidationError


class TravelCarrierWallet(models.Model):
    """A prepaid / credit balance the agency holds with one land-transport
    carrier (e.g. a bus company). One wallet per carrier per company.

    The balance is never typed in by hand: it is always the sum of the
    wallet's ledger lines (travel.carrier.wallet.line), so every unit of
    money can be traced to the movement that created it.
    """
    _name = 'travel.carrier.wallet'
    _description = 'Land Transport Carrier Wallet'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'carrier_id'

    name = fields.Char(compute='_compute_name', store=True, readonly=True)
    carrier_id = fields.Many2one(
        'res.partner', string='Carrier', required=True, tracking=True,
        domain=[('is_company', '=', True)], ondelete='restrict',
        help='The land-transport company this wallet belongs to.')
    company_id = fields.Many2one(
        'res.company', string='Company', required=True, index=True,
        default=lambda self: self.env.company)
    currency_id = fields.Many2one(
        'res.currency', string='Currency', required=True,
        default=lambda self: self.env.company.currency_id)
    commission_rate = fields.Float(
        string='Commission Rate (%)', default=0.0, tracking=True,
        help='Percentage of every booking draw that the carrier grants '
             'back to the agency as commission credit.')
    active = fields.Boolean(default=True)
    line_ids = fields.One2many(
        'travel.carrier.wallet.line', 'wallet_id', string='Wallet Movements')
    balance = fields.Monetary(
        string='Balance', compute='_compute_balance', store=True,
        currency_field='currency_id',
        help='Sum of all ledger movements. A negative balance means the '
             'agency owes the carrier (bookings made on credit).')

    _travel_carrier_wallet_uniq = models.Constraint(
        'unique(carrier_id, company_id)',
        'A wallet already exists for this carrier in this company.',
    )

    @api.depends('carrier_id')
    def _compute_name(self):
        for wallet in self:
            wallet.name = _('%s Wallet') % wallet.carrier_id.display_name \
                if wallet.carrier_id else _('Carrier Wallet')

    @api.depends('line_ids.amount')
    def _compute_balance(self):
        for wallet in self:
            wallet.balance = sum(wallet.line_ids.mapped('amount'))

    @api.constrains('commission_rate')
    def _check_commission_rate(self):
        for wallet in self:
            if wallet.commission_rate < 0 or wallet.commission_rate > 100:
                raise ValidationError(
                    _('The commission rate must be between 0 and 100.'))

    def action_open_topup_wizard(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Top Up Carrier Wallet'),
            'res_model': 'travel.carrier.wallet.topup',
            'view_mode': 'form',
            'target': 'new',
            'context': {'default_wallet_id': self.id},
        }


class TravelCarrierWalletLine(models.Model):
    """One movement in a carrier wallet — an append-only ledger.

    SIGN CONVENTION (amount):
      * positive amount  -> the agency's balance at the carrier GROWS
        (top-up paid in advance, commission granted by the carrier,
        settlement payment, reversal of a draw).
      * negative amount  -> the balance SHRINKS
        (a booking draw, reversal of a top-up or of a commission).

    balance(wallet) == sum(amount of its lines), always.

    Posted lines are immutable: write() and unlink() raise for every
    normal call path. Corrections happen only through new 'reversal'
    lines that point at the line they cancel (reversal_of_id). The one
    escape hatch is the 'allow_ledger_edit' context key, reserved for
    administrator maintenance through the server shell (e.g. removing
    test data); the user interface never sets it.
    """
    _name = 'travel.carrier.wallet.line'
    _description = 'Carrier Wallet Movement'
    _order = 'date desc, id desc'

    wallet_id = fields.Many2one(
        'travel.carrier.wallet', string='Wallet', required=True,
        ondelete='restrict', index=True)
    company_id = fields.Many2one(
        related='wallet_id.company_id', store=True, index=True)
    currency_id = fields.Many2one(
        related='wallet_id.currency_id', store=True)
    date = fields.Date(
        string='Date', required=True, default=fields.Date.context_today)
    line_type = fields.Selection([
        ('topup', 'Top-up'),
        ('booking_draw', 'Booking Draw'),
        ('commission', 'Booking Commission'),
        ('settlement', 'Settlement'),
        ('reversal', 'Reversal'),
    ], string='Type', required=True, default='topup')
    amount = fields.Monetary(
        string='Amount', required=True, currency_field='currency_id',
        help='Signed amount: positive increases the wallet balance, '
             'negative decreases it.')
    booking_id = fields.Many2one(
        'travel.booking', string='Booking', ondelete='restrict', index=True)
    reversal_of_id = fields.Many2one(
        'travel.carrier.wallet.line', string='Reverses Movement',
        ondelete='restrict',
        help='The original movement this reversal cancels.')
    note = fields.Char(string='Note')

    @api.constrains('amount')
    def _check_amount_not_zero(self):
        for line in self:
            if line.currency_id and line.currency_id.is_zero(line.amount):
                raise ValidationError(
                    _('A wallet movement amount cannot be zero.'))

    def write(self, vals):
        if not self.env.context.get('allow_ledger_edit'):
            raise UserError(_(
                'Carrier wallet movements cannot be modified. '
                'Record a reversal movement instead.'))
        return super().write(vals)

    def unlink(self):
        if not self.env.context.get('allow_ledger_edit'):
            raise UserError(_(
                'Carrier wallet movements cannot be deleted. '
                'Record a reversal movement instead.'))
        return super().unlink()


class TravelCarrierWalletTopup(models.TransientModel):
    """Records money the agency hands to the carrier: a prepaid top-up
    (before bookings) or a settlement (paying off credit bookings)."""
    _name = 'travel.carrier.wallet.topup'
    _description = 'Top Up Carrier Wallet'

    wallet_id = fields.Many2one(
        'travel.carrier.wallet', string='Wallet', required=True)
    currency_id = fields.Many2one(related='wallet_id.currency_id')
    line_type = fields.Selection([
        ('topup', 'Top-up'),
        ('settlement', 'Settlement'),
    ], string='Type', required=True, default='topup')
    amount = fields.Monetary(
        string='Amount', required=True, currency_field='currency_id')
    date = fields.Date(
        string='Date', required=True, default=fields.Date.context_today)
    note = fields.Char(string='Note')

    def action_apply(self):
        self.ensure_one()
        if self.currency_id.is_zero(self.amount) or self.amount < 0:
            raise UserError(_('Enter an amount greater than zero.'))
        self.env['travel.carrier.wallet.line'].create({
            'wallet_id': self.wallet_id.id,
            'line_type': self.line_type,
            'amount': self.amount,
            'date': self.date,
            'note': self.note,
        })
        return {
            'type': 'ir.actions.act_window',
            'name': _('Carrier Wallet'),
            'res_model': 'travel.carrier.wallet',
            'res_id': self.wallet_id.id,
            'view_mode': 'form',
            'target': 'current',
        }
