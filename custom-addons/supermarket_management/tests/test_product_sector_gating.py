# -*- coding: utf-8 -*-
from odoo.tests import TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestProductSectorGating(TransactionCase):
    def test_supermarket_fields_gated_on_module_installed(self):
        tmpl = self.env['product.template'].create({'name': 'Gate Test'})
        self.assertTrue(tmpl.supermarket_module_installed)
        arch = self.env['product.template'].get_view(
            view_id=self.env.ref(
                'product.product_template_only_form_view').id)['arch']
        self.assertIn('supermarket_module_installed', arch)
        self.assertIn('supermarket_shelf', arch)
