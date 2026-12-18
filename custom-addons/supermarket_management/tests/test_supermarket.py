# -*- coding: utf-8 -*-
from datetime import timedelta

from odoo import fields
from odoo.exceptions import UserError, ValidationError
from odoo.tests import TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestSupermarket(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company
        cls.warehouse = cls.env['stock.warehouse'].search(
            [('company_id', '=', cls.company.id)], limit=1)
        cls.stock_loc = cls.warehouse.lot_stock_id
        base_user = cls.env.ref('base.group_user').id
        cls.manager = cls.env['res.users'].create({
            'name': 'SM Manager',
            'login': 'sm_manager@test',
            'group_ids': [
                (4, base_user),
                (4, cls.env.ref(
                    'supermarket_management.group_supermarket_manager').id)],
        })
        cls.cashier = cls.env['res.users'].create({
            'name': 'SM Cashier',
            'login': 'sm_cashier@test',
            'group_ids': [
                (4, base_user),
                (4, cls.env.ref(
                    'supermarket_management.group_supermarket_user').id)],
        })

    # ------------------------------------------------------------------
    # helpers
    # ------------------------------------------------------------------
    def _product(self, name, **kwargs):
        vals = {'name': name, 'type': 'consu', 'is_storable': True}
        vals.update(kwargs)
        return self.env['product.product'].create(vals)

    def _make_pos_order(self, product, qty, price):
        config = self.env['pos.config'].search(
            [('company_id', '=', self.company.id)], limit=1)
        if not config:
            config = self.env['pos.config'].create({
                'name': 'SM Test POS',
                'company_id': self.company.id,
            })
        session = self.env['pos.session'].create({
            'config_id': config.id,
            'user_id': self.env.uid,
        })
        session.write({'state': 'opened'})
        total = qty * price
        order = self.env['pos.order'].create({
            'session_id': session.id,
            'company_id': self.company.id,
            'amount_tax': 0.0,
            'amount_total': total,
            'amount_paid': total,
            'amount_return': 0.0,
            'lines': [(0, 0, {
                'product_id': product.id,
                'qty': qty,
                'price_unit': price,
                'price_subtotal': total,
                'price_subtotal_incl': total,
            })],
        })
        order.write({'state': 'done'})
        return order

    # ------------------------------------------------------------------
    # 1. Barcode discipline (empirical: core constraint)
    # ------------------------------------------------------------------
    def test_barcode_duplicate_rejected(self):
        self._product('Barcode One', barcode='6291000000011')
        with self.assertRaises(ValidationError):
            self._product('Barcode Two', barcode='6291000000011')

    # ------------------------------------------------------------------
    # 2. Waste & shrinkage
    # ------------------------------------------------------------------
    def test_waste_scraps_stock_and_costs(self):
        product = self._product('Waste Milk', standard_price=4.0)
        self.env['stock.quant']._update_available_quantity(
            product, self.stock_loc, 50)
        record = self.env['supermarket.waste.record'].create({
            'product_id': product.id,
            'qty': 5,
            'reason': 'expired',
            'location_id': self.stock_loc.id,
        })
        record.action_validate()
        self.assertEqual(record.state, 'done')
        self.assertTrue(record.scrap_id)
        self.assertEqual(record.cost_amount, 20.0)
        self.assertEqual(
            product.with_company(self.company.id).qty_available, 45)

    # ------------------------------------------------------------------
    # 3. Expiry buckets
    # ------------------------------------------------------------------
    def test_expiry_buckets(self):
        today = fields.Date.context_today(self)
        template = self.env['product.template'].create({
            'name': 'Bucket Yogurt',
            'type': 'consu',
            'is_storable': True,
            'tracking': 'lot',
            'use_expiration_date': True,
            'standard_price': 2.0,
        })
        product = template.product_variant_id
        cases = {-1: 'expired', 0: 'today', 1: 'd1', 2: 'd2',
                 3: 'd7', 5: 'd7', 20: 'd30', 60: 'later', 90: 'later'}
        for days, expected in cases.items():
            lot = self.env['stock.lot'].create({
                'name': 'LOT-%s' % days,
                'product_id': product.id,
                'company_id': self.company.id,
                'expiration_date': fields.Datetime.to_string(
                    fields.Datetime.now() + timedelta(days=days)),
            })
            self.env['stock.quant']._update_available_quantity(
                product, self.stock_loc, 10, lot_id=lot)
            quant = self.env['stock.quant'].search([
                ('product_id', '=', product.id),
                ('lot_id', '=', lot.id)], limit=1)
            self.assertEqual(quant.supermarket_expiry_bucket, expected,
                             'days=%s' % days)
            self.assertEqual(quant.supermarket_value_at_risk, 20.0)

    # ------------------------------------------------------------------
    # 3b. Mandatory expiry date at goods receipt
    # ------------------------------------------------------------------
    def _flagged_product(self, name, flagged=True):
        template = self.env['product.template'].create({
            'name': name,
            'type': 'consu',
            'is_storable': True,
            'tracking': 'lot',
            # flagged means either tick; unflagged means neither
            'use_expiration_date': flagged,
            'supermarket_has_expiry': flagged,
            'standard_price': 3.0,
        })
        return template.product_variant_id

    def _receipt_picking(self, product, qty=10):
        supplier = self.env['res.partner'].create(
            {'name': 'Expiry Supplier %s' % product.id})
        po = self.env['purchase.order'].create({
            'partner_id': supplier.id,
            'order_line': [(0, 0, {
                'product_id': product.id,
                'name': product.display_name,
                'product_qty': qty,
                'price_unit': 5.0,
            })],
        })
        po.button_confirm()
        picking = po.picking_ids[0]
        picking.action_assign()
        return picking

    def test_receipt_blocked_without_expiry_date(self):
        product = self._flagged_product('Flagged Milk')
        picking = self._receipt_picking(product)
        line = picking.move_line_ids[0]
        lot = self.env['stock.lot'].create({
            'name': 'MILK-NODATE',
            'product_id': product.id,
            'company_id': self.company.id,
            # core auto-fills today when the key is absent; a truly
            # dateless lot needs the explicit opt-out
            'expiration_date': False,
        })
        line.write({'lot_id': lot.id, 'quantity': 10})
        with self.assertRaises(UserError) as ctx:
            picking.button_validate()
        # our error names the offending product
        self.assertIn('Flagged Milk', str(ctx.exception))
        self.assertNotEqual(picking.state, 'done')

    def test_receipt_blocked_without_lot(self):
        product = self._flagged_product('Flagged Cheese')
        picking = self._receipt_picking(product)
        line = picking.move_line_ids[0]
        line.write({'quantity': 10})
        with self.assertRaises(UserError) as ctx:
            picking.button_validate()
        self.assertIn('Flagged Cheese', str(ctx.exception))
        self.assertNotEqual(picking.state, 'done')

    def test_receipt_passes_with_expiry_date(self):
        product = self._flagged_product('Flagged Yogurt')
        picking = self._receipt_picking(product)
        line = picking.move_line_ids[0]
        lot = self.env['stock.lot'].create({
            'name': 'YOG-DATED',
            'product_id': product.id,
            'company_id': self.company.id,
            'expiration_date': fields.Datetime.to_string(
                fields.Datetime.now() + timedelta(days=30)),
        })
        line.write({'lot_id': lot.id, 'quantity': 10})
        picking.button_validate()
        self.assertEqual(picking.state, 'done')
        self.assertEqual(
            product.with_company(self.company.id).qty_available, 10)

    def test_receipt_unflagged_product_unaffected(self):
        product = self._flagged_product('Plain Rice', flagged=False)
        picking = self._receipt_picking(product)
        line = picking.move_line_ids[0]
        lot = self.env['stock.lot'].create({
            'name': 'RICE-NODATE',
            'product_id': product.id,
            'company_id': self.company.id,
            'expiration_date': False,
        })
        line.write({'lot_id': lot.id, 'quantity': 10})
        picking.button_validate()
        self.assertEqual(picking.state, 'done')

    def test_supermarket_flag_alone_syncs_lot_tracking(self):
        # Ticking only "Has Expiry Date" (no tracking, no core tick)
        # must make the product lot-tracked with expiration dates,
        # otherwise the receipt has nowhere to enter lot/expiry.
        template = self.env['product.template'].create({
            'name': 'Flagged Only Milk',
            'type': 'consu',
            'is_storable': True,
            'supermarket_has_expiry': True,
        })
        self.assertEqual(template.tracking, 'lot')
        self.assertTrue(template.use_expiration_date)
        # and the same when ticked later on an untracked product
        plain = self.env['product.template'].create({
            'name': 'Later Flagged Cheese',
            'type': 'consu',
            'is_storable': True,
        })
        plain.write({'supermarket_has_expiry': True})
        self.assertEqual(plain.tracking, 'lot')
        self.assertTrue(plain.use_expiration_date)
        # removing lot tracking while flagged is refused
        with self.assertRaises(UserError):
            plain.write({'tracking': 'none'})

    def test_receipt_lot_name_without_expiry_blocked(self):
        # Normal receipt flow: type the lot name, no expiry entered.
        # Core used to auto-fill today's date; it must stay empty
        # and validation must block.
        product = self._flagged_product('Flagged Labneh')
        picking = self._receipt_picking(product)
        line = picking.move_line_ids[0]
        self.assertFalse(line.expiration_date)
        line.write({'lot_name': 'LAB-1', 'quantity': 10})
        self.assertFalse(line.expiration_date)
        with self.assertRaises(UserError):
            picking.button_validate()
        self.assertNotEqual(picking.state, 'done')

    def test_receipt_lot_name_with_expiry_passes_and_sets_lot(self):
        product = self._flagged_product('Flagged Cream')
        picking = self._receipt_picking(product)
        line = picking.move_line_ids[0]
        expiry = fields.Datetime.now() + timedelta(days=45)
        line.write({
            'lot_name': 'CRM-1',
            'quantity': 10,
            'expiration_date': fields.Datetime.to_string(expiry),
        })
        picking.button_validate()
        self.assertEqual(picking.state, 'done')
        self.assertTrue(line.lot_id)
        self.assertEqual(line.lot_id.name, 'CRM-1')
        self.assertEqual(line.lot_id.expiration_date, expiry)

    def test_receipt_core_flag_only_blocked(self):
        # Core "Use Expiration Date" alone (supermarket tick off)
        # also makes expiry mandatory at receipt.
        template = self.env['product.template'].create({
            'name': 'Core Flagged Dates',
            'type': 'consu',
            'is_storable': True,
            'tracking': 'lot',
            'use_expiration_date': True,
        })
        picking = self._receipt_picking(template.product_variant_id)
        line = picking.move_line_ids[0]
        line.write({'lot_name': 'DATES-1', 'quantity': 10})
        with self.assertRaises(UserError):
            picking.button_validate()
        self.assertNotEqual(picking.state, 'done')

    def test_receipt_unflagged_untracked_passes_without_expiry(self):
        template = self.env['product.template'].create({
            'name': 'Plain Sugar',
            'type': 'consu',
            'is_storable': True,
        })
        picking = self._receipt_picking(template.product_variant_id)
        line = picking.move_line_ids[0]
        self.assertFalse(line.supermarket_expiry_required)
        line.write({'quantity': 10})
        picking.button_validate()
        self.assertEqual(picking.state, 'done')

    def test_internal_move_of_flagged_product_unaffected(self):
        # the block guards supplier receipts only: an internal move
        # of the same flagged product with a dateless lot validates
        product = self._flagged_product('Flagged Juice')
        lot = self.env['stock.lot'].create({
            'name': 'JUICE-NODATE',
            'product_id': product.id,
            'company_id': self.company.id,
            'expiration_date': False,
        })
        self.env['stock.quant']._update_available_quantity(
            product, self.stock_loc, 8, lot_id=lot)
        shelf = self.env['stock.location'].create({
            'name': 'Expiry Shelf',
            'usage': 'internal',
            'location_id': self.warehouse.view_location_id.id,
            'company_id': self.company.id,
        })
        picking = self.env['stock.picking'].create({
            'picking_type_id': self.warehouse.int_type_id.id,
            'location_id': self.stock_loc.id,
            'location_dest_id': shelf.id,
            'move_ids': [(0, 0, {
                'product_id': product.id,
                'product_uom_qty': 5,
                'product_uom': product.uom_id.id,
                'location_id': self.stock_loc.id,
                'location_dest_id': shelf.id,
            })],
        })
        picking.action_confirm()
        picking.action_assign()
        line = picking.move_line_ids[0]
        line.write({'quantity': 5})
        picking.button_validate()
        self.assertEqual(picking.state, 'done')

    # ------------------------------------------------------------------
    # 4. Debt book: balance, aging, over-limit
    # ------------------------------------------------------------------
    def _invoice(self, partner, amount, days_ago=0):
        today = fields.Date.context_today(self)
        move = self.env['account.move'].create({
            'move_type': 'out_invoice',
            'partner_id': partner.id,
            'invoice_date': today - timedelta(days=days_ago),
            'invoice_date_due': today - timedelta(days=days_ago),
            'invoice_line_ids': [(0, 0, {
                'name': 'Credit sale',
                'quantity': 1,
                'price_unit': amount,
            })],
        })
        move.action_post()
        return move

    def test_debt_balance_aging_and_over_limit(self):
        partner = self.env['res.partner'].create({
            'name': 'Debtor Ahmed',
            'supermarket_credit_limit': 1000.0,
        })
        self._invoice(partner, 400.0, days_ago=5)
        self._invoice(partner, 500.0, days_ago=45)
        self._invoice(partner, 300.0, days_ago=75)
        partner.invalidate_recordset()
        self.assertEqual(partner.supermarket_debt_balance, 1200.0)
        self.assertEqual(partner.supermarket_debt_current, 400.0)
        self.assertEqual(partner.supermarket_debt_30, 500.0)
        self.assertEqual(partner.supermarket_debt_60, 300.0)
        self.assertTrue(partner.supermarket_over_limit)
        # the debt book domain finds him
        found = self.env['res.partner'].search(
            [('supermarket_debt_balance', '>', 0)])
        self.assertIn(partner, found)

    def test_credit_enforce_blocks_and_allows(self):
        partner = self.env['res.partner'].create({
            'name': 'Debtor Sara',
            'supermarket_credit_limit': 100.0,
        })
        self.company.supermarket_credit_enforce = False
        self._invoice(partner, 150.0)  # allowed: visibility only
        self.company.supermarket_credit_enforce = True
        with self.assertRaises(ValidationError):
            self._invoice(partner, 10.0)  # 150 + 10 > 100 → blocked

    def test_whatsapp_reminder_wizard(self):
        partner = self.env['res.partner'].create({
            'name': 'Debtor Khaled',
            'phone': '777123456',
            'supermarket_credit_limit': 500.0,
        })
        self._invoice(partner, 250.0)
        action = partner.action_supermarket_debt_reminder()
        wizard = self.env['supermarket.debt.reminder'].browse(
            action['res_id'])
        self.assertEqual(wizard.phone, '967777123456')
        self.assertIn('250', wizard.message)
        url_action = wizard.action_open_whatsapp()
        self.assertEqual(url_action['type'], 'ir.actions.act_url')
        self.assertIn('wa.me/967777123456', url_action['url'])

    # ------------------------------------------------------------------
    # 5. Price update wizard (dual zone)
    # ------------------------------------------------------------------
    def test_price_update_wizard_math(self):
        categ = self.env['product.category'].create({
            'name': 'Dairy SM', 'supermarket_margin_percent': 25.0})
        template = self.env['product.template'].create({
            'name': 'Price Cheese',
            'categ_id': categ.id,
            'list_price': 90.0,
            'standard_price': 80.0,
        })
        product = template.product_variant_id
        supplier = self.env['res.partner'].create({'name': 'Supplier Co'})
        bill = self.env['account.move'].create({
            'move_type': 'in_invoice',
            'partner_id': supplier.id,
            'invoice_line_ids': [(0, 0, {
                'product_id': product.id,
                'name': 'Cheese supply',
                'quantity': 10,
                'price_unit': 100.0,
            })],
        })
        self.company.supermarket_aden_factor = 3.0
        action = bill.with_user(self.manager) \
            .action_supermarket_price_update()
        wizard = self.env['supermarket.price.update'].browse(
            action['res_id'])
        line = wizard.line_ids.filtered(
            lambda l: l.product_id == product)
        self.assertTrue(line)
        # 100 × 1.25 = 125 (Sanaa), × 3.0 = 375 (Aden)
        self.assertEqual(line.new_price_sanaa, 125.0)
        self.assertEqual(line.new_price_aden, 375.0)
        self.assertEqual(line.old_price, 90.0)
        wizard.action_apply()
        self.assertEqual(template.list_price, 125.0)
        self.assertEqual(product.standard_price, 100.0)
        aden = self.env.ref('supermarket_management.pricelist_aden')
        item = self.env['product.pricelist.item'].search([
            ('pricelist_id', '=', aden.id),
            ('product_tmpl_id', '=', template.id)], limit=1)
        self.assertTrue(item)
        self.assertEqual(item.fixed_price, 375.0)
        self.assertIn('Price Cheese', wizard.summary)

    # ------------------------------------------------------------------
    # 6. PIN-hidden profit
    # ------------------------------------------------------------------
    def test_pin_flow(self):
        Dashboard = self.env['supermarket.dashboard']
        self.assertFalse(Dashboard.pin_is_set(self.env))
        setter = self.env['supermarket.pin.set'].with_user(
            self.manager).create({
                'new_pin': '4321', 'confirm_pin': '4321'})
        setter.action_set_pin()
        self.assertTrue(Dashboard.pin_is_set(self.env))
        # stored value is a hash, never the PIN itself
        stored = self.env['ir.config_parameter'].sudo().get_param(
            'supermarket_management.owner_pin_hash')
        self.assertNotEqual(stored, '4321')
        self.assertEqual(len(stored), 64)
        # wrong PIN rejected
        bad = self.env['supermarket.pin.verify'].create({'pin': '0000'})
        with self.assertRaises(UserError):
            bad.action_verify()
        # without a token, profit stays hidden even for the manager
        dash = Dashboard.with_user(self.manager).create({})
        self.assertFalse(dash.profit_visible)
        self.assertEqual(dash.today_profit, 0.0)
        # right PIN reveals
        good = self.env['supermarket.pin.verify'].with_user(
            self.manager).create({'pin': '4321'})
        good.action_verify()
        self.assertTrue(Dashboard.pin_token_valid(
            self.env, self.manager.id))
        dash2 = Dashboard.with_user(self.manager).create({})
        self.assertTrue(dash2.profit_visible)

    def test_profit_math_with_pos_order(self):
        product = self._product('Profit Rice', standard_price=60.0,
                                list_price=100.0)
        self._make_pos_order(product, 2, 100.0)
        Dashboard = self.env['supermarket.dashboard']
        Dashboard.pin_grant_token(self.env, self.env.uid)
        dash = Dashboard.create({})
        self.assertTrue(dash.profit_visible)
        # 2 × (100 − 60) = 80 estimated profit; sales = 200
        self.assertEqual(dash.today_sales, 200.0)
        self.assertEqual(dash.today_orders, 1)
        self.assertEqual(dash.today_profit, 80.0)

    # ------------------------------------------------------------------
    # 7. Grocery mode menu visibility
    # ------------------------------------------------------------------
    def test_grocery_mode_group_switch(self):
        full = self.env.ref('supermarket_management.group_supermarket_full')
        company = self.company
        # default profile = supermarket: applying grants the full group
        company.store_profile = 'supermarket'
        company.action_apply_store_profile()
        self.assertIn(full, self.cashier.group_ids)
        expiry_menu = self.env.ref(
            'supermarket_management.menu_supermarket_expiry')
        self.assertIn(full, expiry_menu.group_ids)
        # grocery profile: group revoked → advanced menus hidden,
        # simple menus (debt book) stay on the plain user group
        company.store_profile = 'grocery'
        company.action_apply_store_profile()
        self.cashier.invalidate_recordset()
        self.assertNotIn(full, self.cashier.group_ids)
        debt_menu = self.env.ref(
            'supermarket_management.menu_supermarket_debt')
        user_group = self.env.ref(
            'supermarket_management.group_supermarket_user')
        self.assertIn(user_group, debt_menu.group_ids)
        self.assertIn(user_group, self.cashier.group_ids)

    # ------------------------------------------------------------------
    # 8. Replenishment → draft PO
    # ------------------------------------------------------------------
    def test_replenishment_creates_draft_po(self):
        supplier = self.env['res.partner'].create({'name': 'Replenish Co'})
        product = self._product('Replenish Sugar', standard_price=10.0)
        self.env['product.supplierinfo'].create({
            'partner_id': supplier.id,
            'product_tmpl_id': product.product_tmpl_id.id,
            'price': 9.0,
        })
        self.env['stock.quant']._update_available_quantity(
            product, self.stock_loc, 3)
        orderpoint = self.env['stock.warehouse.orderpoint'].create({
            'product_id': product.id,
            'location_id': self.stock_loc.id,
            'product_min_qty': 10,
            'product_max_qty': 50,
        })
        orderpoint.invalidate_recordset()
        self.assertTrue(orderpoint.supermarket_below_min)
        self.assertEqual(orderpoint.supermarket_qty_to_order, 47)
        self.assertEqual(orderpoint.supermarket_last_price, 9.0)
        action = orderpoint.action_supermarket_create_draft_po()
        po = self.env['purchase.order'].search(action['domain'])
        self.assertEqual(len(po), 1)
        self.assertEqual(po.state, 'draft')
        self.assertEqual(po.partner_id, supplier)
        self.assertEqual(po.order_line[0].product_qty, 47)

    # ------------------------------------------------------------------
    # 9. POS receipt WhatsApp (wa.me fallback path)
    # ------------------------------------------------------------------
    def test_pos_receipt_whatsapp_fallback(self):
        if self.env['ir.module.module'].search([
                ('name', '=', 'flousflow_whatsapp'),
                ('state', '=', 'installed')]):
            self.skipTest('flousflow_whatsapp installed: its own '
                          'receipt wizard takes over by design')
        partner = self.env['res.partner'].create({
            'name': 'Walk-in Buyer', 'phone': '777987654'})
        product = self._product('Receipt Tea', list_price=50.0)
        order = self._make_pos_order(product, 1, 50.0)
        order.partner_id = partner
        action = order.action_supermarket_send_receipt_whatsapp()
        self.assertEqual(action['type'], 'ir.actions.act_url')
        self.assertIn('wa.me/967777987654', action['url'])
