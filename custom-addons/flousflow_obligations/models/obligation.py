from datetime import timedelta
import json
import logging
import urllib.request
import urllib.error

from odoo import api, fields, models, _
from odoo.exceptions import UserError, ValidationError

_logger = logging.getLogger(__name__)


class FlousFlowObligation(models.Model):
    _name = 'flousflow.obligation'
    _description = 'FlousFlow Obligation'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'due_date asc, id desc'
    _check_company_auto = True

    name = fields.Char(string='Obligation', required=True, tracking=True)
    reference = fields.Char(string='Reference', copy=False, readonly=True, default='New')
    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company,
                                 index=True, tracking=True)
    partner_id = fields.Many2one('res.partner', string='Payee / Authority', check_company=True)
    employee_id = fields.Many2one('hr.employee', string='Employee', check_company=True)
    category = fields.Selection([
        ('residency', 'Residency Renewal'), ('passport', 'Passport Renewal'),
        ('work_permit', 'Work Permit'), ('insurance', 'Medical Insurance'),
        ('license', 'Commercial License'), ('rent', 'Rent'),
        ('subscription', 'Subscription'), ('government', 'Government Fees'),
        ('other', 'Other Expense'),
    ], default='other', required=True, tracking=True)
    description = fields.Text()
    due_date = fields.Date(required=True, index=True, tracking=True)
    date_from = fields.Date(string='From Date', tracking=True,
                            help='Start of the obligation period, e.g. visa validity start.')
    date_to = fields.Date(string='To Date (End)', tracking=True,
                          help='End of the obligation period. When set, it drives the due date.')
    reminder_days_before = fields.Integer(string='Remind Before (Days)', default=7, tracking=True,
                                          help='Remind this many days before the end/due date.')
    reminder_date = fields.Date(string='Reminder Date', compute='_compute_reminder_date',
                                store=True, index=True, readonly=True)
    days_remaining = fields.Integer(string='Days Remaining', compute='_compute_days_remaining')
    recurrence = fields.Selection([('none', 'One Time'), ('monthly', 'Monthly'),
                                   ('quarterly', 'Quarterly'), ('yearly', 'Yearly')],
                                  default='none', required=True)
    amount = fields.Monetary(required=True, tracking=True)
    currency_id = fields.Many2one('res.currency', related='company_id.currency_id', store=True)
    amount_paid = fields.Monetary(compute='_compute_amounts', store=True, currency_field='currency_id')
    balance_due = fields.Monetary(compute='_compute_amounts', store=True, currency_field='currency_id')
    fine_amount = fields.Monetary(compute='_compute_amounts', store=True, currency_field='currency_id')
    total_due = fields.Monetary(compute='_compute_amounts', store=True, currency_field='currency_id')
    responsible_id = fields.Many2one('res.users', string='Responsible', default=lambda self: self.env.user,
                                     tracking=True)
    phone = fields.Char(string='WhatsApp Number')
    payment_ids = fields.One2many('flousflow.obligation.payment', 'obligation_id', string='Payments')
    fine_ids = fields.One2many('flousflow.obligation.fine', 'obligation_id', string='Fines')
    state = fields.Selection([('draft', 'Draft'), ('open', 'Open'), ('overdue', 'Overdue'),
                              ('paid', 'Paid'), ('cancelled', 'Cancelled')],
                             default='draft', required=True, tracking=True, index=True)
    last_reminder_key = fields.Char(copy=False)
    last_reminder_date = fields.Datetime(readonly=True)
    account_move_id = fields.Many2one('account.move', string='Related Journal Entry', copy=False,
                                      check_company=True, help='Optional accounting document reference; no entry is created automatically.')
    attachment_count = fields.Integer(compute='_compute_attachment_count')

    @api.depends('payment_ids.amount', 'fine_ids.amount', 'fine_ids.state', 'amount')
    def _compute_amounts(self):
        for rec in self:
            rec.amount_paid = sum(rec.payment_ids.mapped('amount'))
            rec.fine_amount = sum(rec.fine_ids.filtered(lambda f: f.state == 'approved').mapped('amount'))
            rec.balance_due = max(rec.amount - rec.amount_paid, 0.0)
            rec.total_due = rec.balance_due + rec.fine_amount

    @api.depends('date_to', 'due_date', 'reminder_days_before')
    def _compute_reminder_date(self):
        for rec in self:
            base = rec.date_to or rec.due_date
            if base:
                rec.reminder_date = base - timedelta(days=max(rec.reminder_days_before or 0, 0))
            else:
                rec.reminder_date = False

    @api.depends('date_to', 'due_date')
    def _compute_days_remaining(self):
        today = fields.Date.today()
        for rec in self:
            base = rec.date_to or rec.due_date
            rec.days_remaining = (base - today).days if base else 0

    @api.onchange('date_to')
    def _onchange_date_to(self):
        if self.date_to:
            self.due_date = self.date_to

    def _compute_attachment_count(self):
        for rec in self:
            rec.attachment_count = self.env['ir.attachment'].search_count([
                ('res_model', '=', rec._name), ('res_id', '=', rec.id)])

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('date_to'):
                vals['due_date'] = vals['date_to']
            if vals.get('reference', 'New') == 'New':
                vals['reference'] = self.env['ir.sequence'].next_by_code('flousflow.obligation') or 'New'
        return super().create(vals_list)

    def write(self, vals):
        if vals.get('date_to'):
            vals = dict(vals, due_date=vals['date_to'])
        return super().write(vals)

    @api.constrains('amount', 'due_date', 'date_from', 'date_to', 'reminder_days_before')
    def _check_values(self):
        for rec in self:
            if rec.amount <= 0:
                raise ValidationError(_('The obligation amount must be greater than zero.'))
            if rec.date_from and rec.date_to and rec.date_from > rec.date_to:
                raise ValidationError(_('The start date must be before the end date.'))
            if rec.reminder_days_before < 0:
                raise ValidationError(_('Reminder days before cannot be negative.'))

    def action_confirm(self):
        for rec in self:
            if rec.state != 'draft':
                continue
            rec.state = 'overdue' if rec.due_date < fields.Date.today() else 'open'
            rec.message_post(body=_('Obligation confirmed.'))
        return True

    def action_cancel(self):
        self.write({'state': 'cancelled'})

    def action_reset_draft(self):
        self.write({'state': 'draft'})

    def action_register_payment(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window', 'name': _('Register Payment'),
            'res_model': 'flousflow.obligation.payment', 'view_mode': 'form',
            'target': 'new', 'context': {'default_obligation_id': self.id,
                                        'default_amount': self.balance_due,
                                        'default_payment_date': fields.Date.today()},
        }

    def action_view_fines(self):
        self.ensure_one()
        return {'type': 'ir.actions.act_window', 'name': _('Fines'),
                'res_model': 'flousflow.obligation.fine', 'view_mode': 'list,form',
                'domain': [('obligation_id', '=', self.id)],
                'context': {'default_obligation_id': self.id}}

    def _notify_whatsapp(self, message):
        self.ensure_one()
        params = self.env['ir.config_parameter'].sudo()
        endpoint = params.get_param('flousflow_obligations.whatsapp_webhook_url')
        token = params.get_param('flousflow_obligations.whatsapp_webhook_token')
        if not endpoint or not self.phone:
            return False
        payload = json.dumps({'to': self.phone, 'message': message,
                              'company': self.company_id.name,
                              'reference': self.reference}).encode('utf-8')
        request = urllib.request.Request(endpoint, data=payload,
            headers={'Content-Type': 'application/json', **({'Authorization': 'Bearer ' + token} if token else {})},
            method='POST')
        try:
            with urllib.request.urlopen(request, timeout=10) as response:
                return 200 <= response.status < 300
        except (urllib.error.URLError, TimeoutError, ValueError) as error:
            _logger.warning('FlousFlow WhatsApp reminder failed for %s: %s', self.reference, error)
            return False

    @api.model
    def _cron_check_obligations(self):
        today = fields.Date.today()
        records = self.search([('state', 'in', ['open', 'overdue']), ('due_date', '!=', False)])
        for rec in records:
            if rec.due_date < today and rec.state == 'open':
                rec.state = 'overdue'
            days = (rec.due_date - today).days
            if days < 0:
                key, label = 'late-%s' % today.isoformat(), _('overdue')
            elif days == 0:
                key, label = '0', _('due today')
            elif rec.reminder_date and rec.reminder_date <= today:
                key = 'reminder-%s' % rec.reminder_date.isoformat()
                label = _('time to prepare (reminder date reached)')
            elif days == 30:
                key, label = '30', _('due in 30 days')
            elif days == 7:
                key, label = '7', _('due in 7 days')
            else:
                continue
            if rec.last_reminder_key == key:
                continue
            message = _('%(name)s (%(ref)s) is %(status)s. Due date: %(date)s. Outstanding principal: %(amount)s %(currency)s.',
                        name=rec.name, ref=rec.reference, status=label,
                        date=rec.due_date, amount=rec.balance_due, currency=rec.currency_id.name)
            if rec.responsible_id:
                rec.activity_schedule('mail.mail_activity_data_todo',
                    user_id=rec.responsible_id.id, summary=_('Obligation reminder'), note=message,
                    date_deadline=today)
            rec.message_post(body=message, subtype_xmlid='mail.mt_note')
            rec._notify_whatsapp(message)
            rec.write({'last_reminder_key': key, 'last_reminder_date': fields.Datetime.now()})


class FlousFlowObligationPayment(models.Model):
    _name = 'flousflow.obligation.payment'
    _description = 'Obligation Payment'
    _order = 'payment_date desc, id desc'
    _check_company_auto = True

    obligation_id = fields.Many2one('flousflow.obligation', required=True, ondelete='cascade', check_company=True)
    company_id = fields.Many2one(related='obligation_id.company_id', store=True, index=True)
    payment_date = fields.Date(required=True, default=fields.Date.today)
    amount = fields.Monetary(required=True)
    currency_id = fields.Many2one(related='obligation_id.currency_id', store=True)
    reference = fields.Char(string='Receipt / Reference')
    note = fields.Char()

    @api.constrains('amount')
    def _check_amount(self):
        for rec in self:
            if rec.amount <= 0:
                raise ValidationError(_('Payment amount must be greater than zero.'))

    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        for rec in records:
            obligation = rec.obligation_id
            if obligation.amount_paid >= obligation.amount:
                obligation.state = 'paid'
            obligation.message_post(body=_('Payment recorded: %(amount)s %(currency)s.',
                amount=rec.amount, currency=rec.currency_id.name))
        return records
