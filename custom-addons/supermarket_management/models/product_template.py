# -*- coding: utf-8 -*-
from odoo import _, api, fields, models
from odoo.exceptions import UserError


class ProductTemplate(models.Model):
    _inherit = 'product.template'

    # Sector gating: supermarket fields on the product form/list
    # show only while the supermarket sector app is installed
    # (the view/fields are owned by this module and vanish on
    # uninstall; this flag hides them as soon as the module
    # leaves the installed state).
    supermarket_module_installed = fields.Boolean(
        string='Supermarket Sector Installed',
        compute='_compute_supermarket_module_installed')

    @api.depends_context('uid')
    def _compute_supermarket_module_installed(self):
        installed = bool(self.env['ir.module.module'].sudo().search_count(
            [('name', '=', 'supermarket_management'),
             ('state', '=', 'installed')]))
        for tmpl in self:
            tmpl.supermarket_module_installed = installed

    supermarket_shelf = fields.Char(
        string='Shelf / Aisle',
        help='Where this product sits in the store, e.g. '
             '“Aisle 3 — Shelf B”. Used by staff to find and '
             'restock products quickly.')
    supermarket_has_expiry = fields.Boolean(
        string='Has Expiry Date',
        help='When set, this product is tracked by lot and uses '
             'expiration dates, and receiving it from a supplier is '
             'blocked until a lot and its expiration date are '
             'entered on the receipt.')

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('supermarket_has_expiry'):
                # Expiry lives on the lot in core, so a flagged
                # product must be lot-tracked with expiration dates
                # enabled; otherwise a receipt has nowhere to enter
                # the lot/expiry and receiving is a dead end.
                if vals.get('tracking', 'none') == 'none':
                    vals['tracking'] = 'lot'
                vals['use_expiration_date'] = True
        return super().create(vals_list)

    def write(self, vals):
        if vals.get('supermarket_has_expiry'):
            # Per record, so serial-tracked products keep serial
            # tracking while untracked ones become lot-tracked.
            for tmpl in self:
                tmpl_vals = dict(vals)
                tracking = tmpl_vals.get('tracking', tmpl.tracking)
                if tracking == 'none':
                    tmpl_vals['tracking'] = 'lot'
                tmpl_vals['use_expiration_date'] = True
                super(ProductTemplate, tmpl).write(tmpl_vals)
            return True
        if (vals.get('tracking') == 'none'
                and 'supermarket_has_expiry' not in vals
                and any(self.mapped('supermarket_has_expiry'))):
            raise UserError(_(
                'This product is marked as having an expiry date, so '
                'lot tracking cannot be removed. Untick '
                '"Has Expiry Date" first.'))
        return super().write(vals)
