from odoo import api, fields, models

from .order import CATEGORIES


class ProductTemplate(models.Model):
    _inherit = 'product.template'

    # Sector gating: carpentry fields on the product form show
    # only while the carpentry sector app is installed (the
    # view/fields are owned by this module and vanish on
    # uninstall; this flag hides them as soon as the module
    # leaves the installed state).
    carpentry_module_installed = fields.Boolean(
        'قطاع المنجرة مثبّت',
        compute='_compute_carpentry_module_installed')

    @api.depends_context('uid')
    def _compute_carpentry_module_installed(self):
        installed = bool(self.env['ir.module.module'].sudo().search_count(
            [('name', '=', 'carpentry_workshop'),
             ('state', '=', 'installed')]))
        for tmpl in self:
            tmpl.carpentry_module_installed = installed

    carpentry_manufactured = fields.Boolean('يُصنَّع في المنجرة')
    carpentry_category = fields.Selection(CATEGORIES, 'تصنيف المنجرة')
