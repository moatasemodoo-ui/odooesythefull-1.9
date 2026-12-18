from odoo.exceptions import UserError
from odoo.tests import TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestPurchaseAdditionalCosts(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company
        cls.category = cls.env['product.category'].create({
            'name': 'Additional Costs Test Category',
            'property_cost_method': 'average',
            'property_valuation': 'real_time',
        })
        cls.products = cls.env['product.product']
        for name, weight, volume in (
                ('Additional Cost A', 1.0, 2.0),
                ('Additional Cost B', 2.0, 1.0),
                ('Additional Cost C', 3.0, 1.0)):
            cls.products |= cls.env['product.product'].create({
                'name': name,
                'type': 'consu',
                'is_storable': True,
                'categ_id': cls.category.id,
                'weight': weight,
                'volume': volume,
                'purchase_ok': True,
            })
        cls.vendor = cls.env['res.partner'].create({
            'name': 'Additional Costs Vendor', 'supplier_rank': 1})
        cls.order = cls.env['purchase.order'].create({
            'partner_id': cls.vendor.id,
            'order_line': [
                (0, 0, {'product_id': cls.products[0].id, 'product_qty': 10,
                        'price_unit': 100}),
                (0, 0, {'product_id': cls.products[1].id, 'product_qty': 20,
                        'price_unit': 200}),
                (0, 0, {'product_id': cls.products[2].id, 'product_qty': 30,
                        'price_unit': 100}),
            ],
        })
        cls.order.button_confirm()
        for picking in cls.order.picking_ids:
            picking.action_assign()
            for move in picking.move_ids:
                move.quantity = move.product_uom_qty
            picking.button_validate()
        cls.order.action_create_invoice()
        cls.bill = cls.order.invoice_ids[:1]
        cls.bill.invoice_date = cls.bill.date
        cls.bill.action_post()

    def _wizard(self, cost_specs, scope='all', selected=None):
        wizard = self.env['esy.purchase.additional.cost.wizard'].with_context(
            default_purchase_order_id=self.order.id,
            default_vendor_bill_id=self.bill.id).create({
                'purchase_order_id': self.order.id,
                'vendor_bill_id': self.bill.id,
                'picking_ids': [(6, 0, self.order.picking_ids.ids)],
                'apply_scope': scope,
                'selected_purchase_line_ids': [
                    (6, 0, (selected or self.order.order_line).ids)],
                'currency_id': self.company.currency_id.id,
            })
        wizard.cost_line_ids.unlink()
        account = wizard._default_expense_account(self.company)
        for cost_type, amount, method in cost_specs:
            self.env['esy.purchase.additional.cost.wizard.line'].create({
                'wizard_id': wizard.id,
                'cost_type': cost_type,
                'name': cost_type,
                'product_id': wizard._product_for_type(cost_type).id,
                'account_id': account.id,
                'split_method': method,
                'amount_currency': amount,
            })
        return wizard

    def test_distribution_preview_and_apply(self):
        wizard = self._wizard([
            ('shipping', 1000, 'quantity'),
            ('customs', 400, 'value'),
            ('insurance', 200, 'equal'),
        ])
        values = wizard._compute_distribution()
        self.assertEqual(
            [round(value['total_loaded'], 2) for value in values],
            [283.34, 600.0, 716.66])
        self.assertEqual(
            [round(value['final_unit_cost'], 2) for value in values],
            [128.33, 230.0, 123.89])
        action = wizard.action_apply()
        operation = self.env['esy.purchase.additional.cost'].browse(action['res_id'])
        self.assertEqual(operation.state, 'done')
        self.assertAlmostEqual(
            sum(operation.landed_cost_id.valuation_adjustment_lines.mapped(
                'additional_landed_cost')), 1600)
        self.assertTrue(operation.account_move_id)
        self.assertAlmostEqual(
            sum(operation.account_move_id.line_ids.mapped('debit')),
            sum(operation.account_move_id.line_ids.mapped('credit')))
        duplicate = self._wizard([
            ('shipping', 1000, 'quantity'),
            ('customs', 400, 'value'),
            ('insurance', 200, 'equal'),
        ])
        with self.assertRaises(UserError):
            duplicate.action_apply()

    def test_weight_and_volume_preview(self):
        wizard = self._wizard([
            ('shipping', 140, 'weight'),
            ('other', 90, 'volume'),
        ])
        values = wizard._compute_distribution()
        # Weights: 10, 40, 90. Volumes: 20, 20, 30.
        self.assertEqual(
            [round(value['shares'][wizard.cost_line_ids[0].id], 2)
             for value in values],
            [10.0, 40.0, 90.0])
        self.assertAlmostEqual(
            sum(value['shares'][wizard.cost_line_ids[1].id] for value in values), 90)

    def test_service_bills_import_and_button_visibility(self):
        journal = self.env['account.journal'].search(
            [('type', '=', 'purchase'), ('company_id', '=', self.company.id)],
            limit=1)
        service_bills = self.env['account.move']
        for label, amount in (('مصاريف الشحن والنقل', 1000),
                              ('الجمارك والتخليص', 400)):
            bill = self.env['account.move'].create({
                'move_type': 'in_invoice',
                'partner_id': self.vendor.id,
                'journal_id': journal.id,
                'invoice_date': self.bill.invoice_date,
                'invoice_line_ids': [(0, 0, {
                    'name': label, 'quantity': 1, 'price_unit': amount})],
            })
            bill.action_post()
            service_bills |= bill
        self.assertFalse(self.bill.esy_additional_costs_loaded)
        wizard = self.env['esy.purchase.additional.cost.wizard'].with_context(
            default_purchase_order_id=self.order.id,
            default_vendor_bill_id=self.bill.id).create({
                'purchase_order_id': self.order.id,
                'vendor_bill_id': self.bill.id,
                'service_bill_ids': [(6, 0, service_bills.ids)],
            })
        wizard.action_import_service_bills()
        self.assertEqual(len(wizard.cost_line_ids), 2)
        self.assertEqual(
            sorted(wizard.cost_line_ids.mapped('cost_type')),
            ['customs', 'shipping'])
        self.assertEqual(
            sorted(wizard.cost_line_ids.mapped('amount_currency')),
            [400.0, 1000.0])
        # Re-import must not duplicate.
        wizard.action_import_service_bills()
        self.assertEqual(len(wizard.cost_line_ids), 2)
        for line in wizard.cost_line_ids:
            line.split_method = (
                'quantity' if line.cost_type == 'shipping' else 'value')
        values = wizard._compute_distribution()
        self.assertEqual(
            [round(value['total_loaded'], 2) for value in values],
            [216.67, 533.33, 650.0])
        action = wizard.action_apply()
        operation = self.env['esy.purchase.additional.cost'].browse(action['res_id'])
        self.assertEqual(operation.state, 'done')
        self.assertEqual(set(operation.service_bill_ids.ids),
                         set(service_bills.ids))
        self.assertTrue(self.bill.esy_additional_costs_loaded)
        operation.action_cancel_operation()
        self.assertFalse(self.bill.esy_additional_costs_loaded)

    def test_resume_draft_operation_from_bill(self):
        wizard = self._wizard([('shipping', 500, 'quantity')])
        wizard.action_preview()
        operation = wizard.operation_id
        self.assertTrue(operation)
        self.assertEqual(operation.state, 'preview')
        self.assertEqual(operation.vendor_bill_id, self.bill)
        self.assertEqual(operation.cost_line_ids.amount_currency, 500)
        self.assertEqual(len(operation.result_line_ids), 3)
        # Bill button resumes the saved draft with full details instead of
        # opening a fresh empty wizard.
        action = self.bill.action_open_additional_costs_wizard()
        self.assertEqual(action['res_model'], 'esy.purchase.additional.cost')
        self.assertEqual(action['res_id'], operation.id)
        # Continuing from the draft reuses the same operation on apply.
        resume = operation.action_resume_wizard()
        resumed = self.env['esy.purchase.additional.cost.wizard'].with_context(
            **resume['context']).create({})
        self.assertEqual(resumed.operation_id, operation)
        self.assertEqual(resumed.cost_line_ids.amount_currency, 500)
        applied = resumed.action_apply()
        self.assertEqual(applied['res_id'], operation.id)
        self.assertEqual(operation.state, 'done')

    def test_avco_standard_price_absorbs_loaded_cost(self):
        # Product created WITH a standard_price in the same transaction as
        # its receipt: the manual product.value entry shares the move
        # timestamp, core AVCO replay skips the receipt move, and without
        # the fix the loaded cost never reaches standard_price.
        product = self.env['product.product'].create({
            'name': 'Additional Cost AVCO',
            'type': 'consu',
            'is_storable': True,
            'categ_id': self.category.id,
            'standard_price': 100,
            'purchase_ok': True,
        })
        order = self.env['purchase.order'].create({
            'partner_id': self.vendor.id,
            'order_line': [(0, 0, {
                'product_id': product.id, 'product_qty': 10,
                'price_unit': 100})],
        })
        order.button_confirm()
        for picking in order.picking_ids:
            picking.action_assign()
            for move in picking.move_ids:
                move.quantity = move.product_uom_qty
            picking.button_validate()
        order.action_create_invoice()
        bill = order.invoice_ids[:1]
        bill.invoice_date = bill.date
        bill.action_post()
        wizard = self.env['esy.purchase.additional.cost.wizard'].with_context(
            default_purchase_order_id=order.id,
            default_vendor_bill_id=bill.id).create({
                'purchase_order_id': order.id,
                'vendor_bill_id': bill.id,
                'picking_ids': [(6, 0, order.picking_ids.ids)],
                'selected_purchase_line_ids': [(6, 0, order.order_line.ids)],
                'currency_id': self.company.currency_id.id,
            })
        wizard.cost_line_ids.unlink()
        self.env['esy.purchase.additional.cost.wizard.line'].create({
            'wizard_id': wizard.id,
            'cost_type': 'shipping',
            'name': 'shipping',
            'product_id': wizard._product_for_type('shipping').id,
            'account_id': wizard._default_expense_account(self.company).id,
            'split_method': 'quantity',
            'amount_currency': 200,
        })
        action = wizard.action_apply()
        operation = self.env['esy.purchase.additional.cost'].browse(
            action['res_id'])
        self.assertEqual(operation.state, 'done')
        self.assertAlmostEqual(product.standard_price, 120)
        # Cancelling reverses the AVCO update symmetrically.
        operation.action_cancel_operation()
        self.assertAlmostEqual(product.standard_price, 100)

    def test_report_header_summary(self):
        account = self.env['account.account'].search(
            [('company_ids', 'in', self.company.id),
             ('account_type', '=', 'expense')], limit=1)

        def cost_line(cost_type, name, amount):
            product = self.env['product.product'].search(
                [('default_code', '=',
                  'ESY-COST-%s' % cost_type.upper())], limit=1)
            return (0, 0, {
                'cost_type': cost_type, 'name': name,
                'product_id': product.id, 'account_id': account.id,
                'amount_currency': amount, 'amount_company': amount})

        operation = self.env['esy.purchase.additional.cost'].create({
            'purchase_order_id': self.order.id,
            'vendor_bill_id': self.bill.id,
            'cost_line_ids': [
                cost_line('shipping', 'شحن', 1000),
                cost_line('customs', 'جمارك', 400),
                cost_line('shipping', 'شحن إضافي', 50),
            ],
        })
        self.assertEqual(operation.partner_id, self.vendor)
        self.assertEqual(operation.purchase_amount_source, 'bill')
        self.assertAlmostEqual(
            operation.purchase_amount_untaxed, self.bill.amount_untaxed)
        totals = {entry['cost_type']: entry['amount']
                  for entry in operation.get_cost_type_totals()}
        self.assertEqual(totals, {
            'shipping': 1050.0, 'customs': 400.0, 'insurance': 0.0,
            'handling': 0.0, 'other': 0.0})
        # Without a linked bill the untaxed value falls back to the PO.
        operation.vendor_bill_id = False
        self.assertEqual(operation.purchase_amount_source, 'purchase_order')
        self.assertAlmostEqual(
            operation.purchase_amount_untaxed, self.order.amount_untaxed)
