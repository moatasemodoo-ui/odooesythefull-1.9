# -*- coding: utf-8 -*-
from odoo import api, fields, models


class ProductTemplate(models.Model):
    """Poultry marking on products.

    A product used by the farm is marked as a poultry product and given
    a purpose: ``consumption`` (feed, vaccines, medicines — issued from
    stock to the farm and consumed) or ``sale`` (live birds, eggs —
    sold, never consumed as an input).  The Inventory app uses these
    two fields to say whether a product belongs to poultry and what it
    is used for.
    """
    _inherit = 'product.template'

    # Sector gating (Ali, 2026-12-13): the Poultry page on the
    # product form shows only while the poultry sector app is
    # installed.  The view/fields already vanish on uninstall
    # (they are owned by this module); this explicit flag also
    # hides the page the moment the module leaves the installed
    # state, and makes the rule visible/testable in the arch.
    poultry_module_installed = fields.Boolean(
        'Poultry Sector Installed',
        compute='_compute_poultry_module_installed')

    @api.depends_context('uid')
    def _compute_poultry_module_installed(self):
        installed = bool(self.env['ir.module.module'].sudo().search_count(
            [('name', '=', 'poultry_farm'), ('state', '=', 'installed')]))
        for tmpl in self:
            tmpl.poultry_module_installed = installed

    is_poultry_product = fields.Boolean(
        'Poultry Product',
        help='حدد هذا المنتج كمنتج دواجن (ينتمي إلى مزرعة الدواجن).')
    poultry_purpose = fields.Selection(
        [('consumption', 'Consumption'), ('sale', 'Sale')],
        string='Poultry Purpose',
        help='الاستهلاك: علف ولقاحات وأدوية تُصرف من المخزون إلى المزرعة. البيع: دجاج حي وبيض يُباع للعملاء.')
