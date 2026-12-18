# -*- coding: utf-8 -*-
from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError


class SupermarketPriceUpdate(models.TransientModel):
    _name = 'supermarket.price.update'
    _description = 'Update Prices from Supplier Document'

    source_label = fields.Char(string='Source Document', readonly=True)
    aden_factor = fields.Float(
        string='Aden Price Factor', required=True,
        help='Aden prices = Sanaa prices × this factor.')
    line_ids = fields.One2many(
        'supermarket.price.update.line', 'wizard_id', string='Lines')
    summary = fields.Text(string='Result Summary', readonly=True)
    state = fields.Selection(
        [('draft', 'Draft'), ('done', 'Applied')],
        default='draft', required=True)

    # ------------------------------------------------------------------
    # Building from a vendor bill / purchase order
    # ------------------------------------------------------------------
    @api.model
    def _build_from_lines(self, source_lines, source_label=''):
        company = self.env.company
        wizard = self.create({
            'source_label': source_label,
            'aden_factor': company.supermarket_aden_factor or 1.0,
        })
        Line = self.env['supermarket.price.update.line']
        seen = set()
        for src in source_lines:
            product = src.product_id
            if not product or product.id in seen:
                continue
            seen.add(product.id)
            template = product.product_tmpl_id
            margin = (template.categ_id.supermarket_margin_percent
                      or company.supermarket_default_margin or 0.0)
            Line.create({
                'wizard_id': wizard.id,
                'product_id': product.id,
                'old_cost': product.standard_price,
                'new_cost': src.price_unit,
                'margin_percent': margin,
                'old_price': template.list_price,
            })
        if not wizard.line_ids:
            raise UserError(_(
                'No product lines were found in the source document.'))
        return wizard

    def _open_action(self, title):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': title,
            'res_model': 'supermarket.price.update',
            'res_id': self.id,
            'view_mode': 'form',
            'target': 'new',
        }

    # ------------------------------------------------------------------
    # Applying
    # ------------------------------------------------------------------
    def _aden_pricelist(self):
        return self.env.ref(
            'supermarket_management.pricelist_aden', raise_if_not_found=False)

    def action_apply(self):
        self.ensure_one()
        if self.state == 'done':
            raise UserError(_('These prices were already applied.'))
        # The wizard is manager-gated at build time (see
        # account_move.action_supermarket_price_update), but the apply
        # step writes product prices/costs and pricelist items, which a
        # supermarket manager does not otherwise have rights to edit.
        # Re-check the gate here, then perform those system writes with
        # sudo so the feature's intended user can actually complete it
        # (flow-test finding 2026-11-30: a manager-only user hit
        # AccessError on product.template and could never apply).
        if not (self.env.user.has_group(
                'supermarket_management.group_supermarket_manager')
                or self.env.user.has_group('base.group_system')):
            raise AccessError(_(
                'Only supermarket managers can update prices.'))
        aden_list = self._aden_pricelist()
        Item = self.env['product.pricelist.item'].sudo()
        summary_lines = []
        for line in self.line_ids:
            template = line.product_id.product_tmpl_id
            old_price = template.list_price
            # Sanaa price becomes the product sale price itself
            # (the Sanaa pricelist is based on the list price).
            template.sudo().list_price = line.new_price_sanaa
            # The new supplier cost updates the product cost too.
            line.product_id.sudo().with_company(
                self.env.company.id).standard_price = line.new_cost
            aden_applied = ''
            if aden_list:
                item = Item.search([
                    ('pricelist_id', '=', aden_list.id),
                    ('product_tmpl_id', '=', template.id),
                    ('applied_on', '=', '1_product'),
                ], limit=1)
                if item:
                    item.fixed_price = line.new_price_aden
                else:
                    Item.create({
                        'pricelist_id': aden_list.id,
                        'product_tmpl_id': template.id,
                        'applied_on': '1_product',
                        'compute_price': 'fixed',
                        'fixed_price': line.new_price_aden,
                    })
                aden_applied = ' → Aden: {:,.2f}'.format(line.new_price_aden)
            summary_lines.append('%s: %s → %s%s' % (
                template.display_name,
                '{:,.2f}'.format(old_price),
                '{:,.2f}'.format(line.new_price_sanaa),
                aden_applied))
        self.write({
            'state': 'done',
            'summary': '\n'.join(summary_lines),
        })
        return self._open_action(_('Prices Updated'))


class SupermarketPriceUpdateLine(models.TransientModel):
    _name = 'supermarket.price.update.line'
    _description = 'Price Update Line'

    wizard_id = fields.Many2one(
        'supermarket.price.update', required=True, ondelete='cascade')
    product_id = fields.Many2one('product.product', string='Product',
                                 required=True)
    old_cost = fields.Float(string='Old Cost', readonly=True)
    new_cost = fields.Float(string='New Cost', required=True)
    margin_percent = fields.Float(string='Margin %', required=True)
    old_price = fields.Float(string='Old Sale Price', readonly=True)
    new_price_sanaa = fields.Float(
        string='New Sanaa Price', compute='_compute_prices',
        store=True, readonly=False)
    new_price_aden = fields.Float(
        string='New Aden Price', compute='_compute_prices',
        store=True, readonly=False)

    @api.depends('new_cost', 'margin_percent', 'wizard_id.aden_factor')
    def _compute_prices(self):
        for line in self:
            sanaa = line.new_cost * (1.0 + (line.margin_percent or 0.0)
                                     / 100.0)
            line.new_price_sanaa = sanaa
            factor = line.wizard_id.aden_factor or 1.0
            line.new_price_aden = sanaa * factor
