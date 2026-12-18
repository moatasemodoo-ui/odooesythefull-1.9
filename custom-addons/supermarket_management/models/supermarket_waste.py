# -*- coding: utf-8 -*-
from odoo import _, api, fields, models
from odoo.exceptions import UserError


class SupermarketWasteRecord(models.Model):
    _name = 'supermarket.waste.record'
    _description = 'Supermarket Waste & Shrinkage Record'
    _order = 'date desc, id desc'
    _check_company_auto = True

    name = fields.Char(string='Reference', readonly=True, copy=False,
                       default=lambda self: _('New'))
    date = fields.Date(string='Date', required=True,
                       default=fields.Date.context_today)
    product_id = fields.Many2one(
        'product.product', string='Product', required=True,
        domain=[('is_storable', '=', True)],
        check_company=True)
    lot_id = fields.Many2one(
        'stock.lot', string='Lot', check_company=True,
        domain="[('product_id', '=', product_id)]")
    qty = fields.Float(string='Quantity', required=True, default=1.0)
    uom_id = fields.Many2one('uom.uom', string='Unit',
                             related='product_id.uom_id', readonly=True)
    reason = fields.Selection(
        [('expired', 'Expired'), ('damaged', 'Damaged'),
         ('broken', 'Broken'), ('theft_loss', 'Theft / Loss'),
         ('other', 'Other')],
        string='Reason', required=True,
        help='A reason is mandatory: untracked shrinkage is how '
             'stores leak money.')
    user_id = fields.Many2one(
        'res.users', string='Recorded By',
        default=lambda self: self.env.user, required=True)
    location_id = fields.Many2one(
        'stock.location', string='Source Location', required=True,
        check_company=True,
        domain=[('usage', '=', 'internal')],
        default=lambda self: self.env['stock.warehouse'].search(
            [('company_id', '=', self.env.company.id)],
            limit=1).lot_stock_id)
    scrap_id = fields.Many2one('stock.scrap', string='Scrap Move',
                               readonly=True, copy=False)
    cost_amount = fields.Monetary(
        string='Waste Cost', currency_field='currency_id',
        readonly=True, copy=False,
        help='Quantity multiplied by the product cost at validation '
             'time.')
    currency_id = fields.Many2one(
        'res.currency', related='company_id.currency_id', readonly=True)
    company_id = fields.Many2one(
        'res.company', string='Company', required=True,
        default=lambda self: self.env.company)
    state = fields.Selection(
        [('draft', 'Draft'), ('done', 'Validated')],
        string='Status', default='draft', required=True)
    note = fields.Text(string='Notes')

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', _('New')) == _('New'):
                vals['name'] = self.env['ir.sequence'].next_by_code(
                    'supermarket.waste.record') or _('New')
        return super().create(vals_list)

    @api.constrains('qty')
    def _check_qty(self):
        for record in self:
            if record.qty <= 0:
                raise UserError(_('The waste quantity must be '
                                  'greater than zero.'))

    def action_validate(self):
        """Validate the record: create and validate a real stock scrap.

        The scrap move is what actually removes the stock; the cost
        snapshot (qty × standard price) feeds the monthly waste
        report.
        """
        for record in self:
            if record.state == 'done':
                continue
            product = record.product_id.with_company(record.company_id.id)
            # Item 7: the waste reason must reach the scrap itself
            # (scrap reason is required there); map to the shared
            # scrap reason tags, creating the tag if missing.
            tag_names = {
                'expired': 'Expired', 'damaged': 'Damaged',
                'broken': 'Broken', 'theft_loss': 'Theft / Loss',
                'other': 'Other',
            }
            Tag = self.env['stock.scrap.reason.tag'].with_context(
                lang='en_US')
            tag = Tag.search(
                [('name', '=', tag_names[record.reason])], limit=1)
            if not tag:
                tag = Tag.create({'name': tag_names[record.reason]})
            scrap = self.env['stock.scrap'].create({
                'product_id': record.product_id.id,
                'scrap_qty': record.qty,
                'lot_id': record.lot_id.id or False,
                'location_id': record.location_id.id,
                'company_id': record.company_id.id,
                'origin': record.name,
                'scrap_reason_tag_ids': [(6, 0, [tag.id])],
            })
            scrap.action_validate()
            # Item 7: cost from the scrap move's real valuation,
            # not a qty x standard-price snapshot.
            move_value = abs(sum(scrap.move_ids.mapped('value')))
            record.write({
                'state': 'done',
                'scrap_id': scrap.id,
                'cost_amount': move_value or (
                    record.qty * product.standard_price),
            })
        return True
