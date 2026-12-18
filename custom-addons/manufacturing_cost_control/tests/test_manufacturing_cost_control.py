# -*- coding: utf-8 -*-
# Part of Manufacturing Cost Control (maintained OdooESY fork, 19.0.1.1.0).
"""Automated execution of the README UAT checklist.

Covers: (1) work-order planned vs actual minutes at the README
work-center rates 30 / 45 / 25 per hour, (2) MO estimated material
(current standard cost) vs actual move valuation (Odoo 19 carries
valuation on stock.move.value; there is no valuation-layer model),
(3) the multi-level PREP -> ASSEMBLY -> PACK case study reproducing
the README reference unit costs 36.00 / 129.30 / 154.70, (4) partial
production with a backorder, (5) scrap valuation vs its moves'
valuation, (6) unbuild: returned material valued from the unbuild's
own return moves, labor shown separately and NOT recovered, (8) the
safety invariant — reading every analytical field creates no
journal entries, no stock moves, and changes no move valuation.
(UAT item 7, AVCO vs the Inventory Valuation journal, is core Odoo
behaviour and stays a manual check; this addon never writes either
side of it.)
"""
from odoo.exceptions import UserError
from odoo.tests.common import TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestManufacturingCostControl(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company
        warehouse = cls.env['stock.warehouse'].search(
            [('company_id', '=', cls.company.id)], limit=1)
        cls.stock_loc = warehouse.lot_stock_id
        Product = cls.env['product.product']

        def mkproduct(name, price):
            return Product.create({
                'name': name, 'is_storable': True,
                'standard_price': price,
            })

        # README case study materials / products.
        cls.paper = mkproduct('MCC Paper', 6.00)
        cls.glue = mkproduct('MCC Glue', 3.30)
        cls.cover = mkproduct('MCC Cover', 0.40)
        cls.wip_paper = mkproduct('MCC WIP-PAPER', 36.00)
        cls.wip_book = mkproduct('MCC WIP-BOOK', 129.30)
        cls.fg_book = mkproduct('MCC FG-BOOK', 154.70)
        # Simple material for the estimate-vs-SVL test.
        cls.comp = mkproduct('MCC Component', 10.00)
        cls.simple = mkproduct('MCC Simple', 25.00)

        Workcenter = cls.env['mrp.workcenter']
        cls.wc30 = Workcenter.create({'name': 'MCC WC30', 'costs_hour': 30.0})
        cls.wc45 = Workcenter.create({'name': 'MCC WC45', 'costs_hour': 45.0})
        cls.wc25 = Workcenter.create({'name': 'MCC WC25', 'costs_hour': 25.0})

        def mkbom(product, lines, operation=None):
            vals = {
                'product_tmpl_id': product.product_tmpl_id.id,
                'product_qty': 1.0, 'type': 'normal',
                'bom_line_ids': [
                    (0, 0, {'product_id': comp.id, 'product_qty': qty})
                    for comp, qty in lines],
            }
            if operation:
                wc, minutes = operation
                # Odoo 19: time_cycle is computed from time_cycle_manual.
                vals['operation_ids'] = [(0, 0, {
                    'name': 'MCC Operation', 'workcenter_id': wc.id,
                    'time_cycle_manual': minutes, 'sequence': 1,
                })]
            return cls.env['mrp.bom'].create(vals)

        cls.bom_paper = mkbom(cls.wip_paper, [(cls.paper, 1.0)],
                              (cls.wc30, 60.0))
        cls.bom_book = mkbom(
            cls.wip_book, [(cls.wip_paper, 1.0), (cls.glue, 1.0)],
            (cls.wc45, 120.0))
        cls.bom_fg = mkbom(cls.fg_book, [(cls.wip_book, 1.0),
                                         (cls.cover, 1.0)],
                           (cls.wc25, 60.0))
        cls.bom_simple = mkbom(cls.simple, [(cls.comp, 2.0)])

        # Seed raw-material stock.
        Quant = cls.env['stock.quant']
        for product in (cls.paper, cls.glue, cls.cover, cls.comp):
            quant = Quant.create({
                'product_id': product.id, 'location_id': cls.stock_loc.id,
                'inventory_quantity': 100.0,
            })
            quant.action_apply_inventory()

    # -- helpers ------------------------------------------------------
    def _produce(self, product, bom, qty=1.0, actual_minutes=None):
        mo = self.env['mrp.production'].create({
            'product_id': product.id, 'product_qty': qty,
            'bom_id': bom.id, 'company_id': self.company.id,
        })
        mo.action_confirm()
        for wo in mo.workorder_ids:
            if actual_minutes is not None:
                wo.duration = actual_minutes
            wo.button_finish()
        mo.button_mark_done()
        self.assertEqual(mo.state, 'done')
        return mo

    # -- UAT 1: work-order standard / actual / variance ---------------
    def test_workorder_labor_math(self):
        mo = self._produce(self.wip_book, self.bom_book, actual_minutes=150.0)
        wo = mo.workorder_ids[0]
        self.assertAlmostEqual(wo.mcc_hourly_rate, 45.0, places=2)
        self.assertAlmostEqual(wo.mcc_standard_duration_hours, 2.0, places=2)
        self.assertAlmostEqual(wo.mcc_actual_duration_hours, 2.5, places=2)
        self.assertAlmostEqual(wo.mcc_standard_labor_cost, 90.0, places=2)
        self.assertAlmostEqual(wo.mcc_actual_labor_cost, 112.5, places=2)
        self.assertAlmostEqual(wo.mcc_time_variance_hours, 0.5, places=2)
        self.assertAlmostEqual(wo.mcc_labor_variance, 22.5, places=2)
        self.assertAlmostEqual(mo.mcc_standard_labor_cost, 90.0, places=2)
        self.assertAlmostEqual(mo.mcc_actual_labor_cost, 112.5, places=2)
        self.assertAlmostEqual(mo.mcc_labor_variance, 22.5, places=2)

    # -- UAT 2: estimated material vs actual move valuation ------------
    def test_mo_material_estimate_vs_actual(self):
        mo = self._produce(self.simple, self.bom_simple)
        self.assertAlmostEqual(mo.mcc_planned_material_cost, 20.0, places=2)
        self.assertAlmostEqual(mo.mcc_actual_material_cost, 20.0, places=2)
        self.assertAlmostEqual(mo.mcc_actual_total_cost, 20.0, places=2)
        self.assertAlmostEqual(mo.mcc_actual_unit_cost, 20.0, places=2)
        self.assertAlmostEqual(mo.mcc_output_valuation, 25.0, places=2)

    # -- UAT 3: multi-level case study (README reference values) -------
    def test_multilevel_case_study(self):
        mo1 = self._produce(self.wip_paper, self.bom_paper,
                            actual_minutes=60.0)
        self.assertAlmostEqual(mo1.mcc_actual_unit_cost, 36.00, places=2)
        mo2 = self._produce(self.wip_book, self.bom_book,
                            actual_minutes=120.0)
        self.assertAlmostEqual(mo2.mcc_actual_unit_cost, 129.30, places=2)
        mo3 = self._produce(self.fg_book, self.bom_fg, actual_minutes=60.0)
        self.assertAlmostEqual(mo3.mcc_actual_material_cost, 129.70, places=2)
        self.assertAlmostEqual(mo3.mcc_actual_labor_cost, 25.0, places=2)
        self.assertAlmostEqual(mo3.mcc_actual_total_cost, 154.70, places=2)
        self.assertAlmostEqual(mo3.mcc_actual_unit_cost, 154.70, places=2)
        self.assertAlmostEqual(mo3.mcc_output_valuation, 154.70, places=2)

    # -- UAT 4: partial production -------------------------------------
    def test_partial_production(self):
        mo = self.env['mrp.production'].create({
            'product_id': self.simple.id, 'product_qty': 4.0,
            'bom_id': self.bom_simple.id, 'company_id': self.company.id,
        })
        mo.action_confirm()
        mo.action_assign()
        mo.qty_producing = 1.0
        # Record consumption for the produced part only (what the
        # shop-floor UI does when the produced quantity is entered):
        # scale each raw move line to the produced share.
        for move in mo.move_raw_ids:
            target = move.product_uom_qty / mo.product_qty * mo.qty_producing
            for i, line in enumerate(move.move_line_ids):
                line.quantity = target if i == 0 else 0.0
                line.picked = True
        # Odoo 19: a partial mark-done returns the backorder wizard;
        # confirming it closes this MO and splits off the remainder.
        action = mo.button_mark_done()
        for _ in range(3):
            if not isinstance(action, dict):
                break
            res_model = action.get('res_model')
            if res_model not in ('mrp.consumption.warning',
                                 'mrp.production.backorder'):
                # Anything else is the closing form-reopen action.
                break
            wizard = self.env[res_model].with_context(
                **action.get('context', {})).create({})
            if res_model == 'mrp.consumption.warning':
                action = wizard.action_confirm()
            else:
                action = wizard.action_backorder()
        self.assertEqual(mo.state, 'done')
        self.assertAlmostEqual(mo.qty_produced, 1.0, places=2)
        self.assertAlmostEqual(mo.mcc_actual_unit_cost, 20.0, places=2)
        backorder = mo.production_group_id.production_ids.filtered(
            lambda p: p.id != mo.id)
        self.assertEqual(len(backorder), 1)
        self.assertAlmostEqual(backorder.product_qty, 3.0, places=2)

    # -- UAT 5: scrap valuation vs its moves' valuation -----------------
    def test_scrap_valuation_matches_moves(self):
        # Odoo 19 scraps into an inventory-usage location (there is
        # no pre-created "scrap" location/xmlid on this build).
        scrap_loc = self.env['stock.location'].search(
            [('usage', '=', 'inventory')], limit=1)
        tag = self.env['stock.scrap.reason.tag'].search(
            [('name', '=', 'Damaged')], limit=1) or \
            self.env['stock.scrap.reason.tag'].create(
                {'name': 'Damaged'})
        scrap = self.env['stock.scrap'].create({
            'product_id': self.comp.id, 'scrap_qty': 2.0,
            'location_id': self.stock_loc.id,
            'scrap_location_id': scrap_loc.id,
            'company_id': self.company.id,
            'scrap_reason_tag_ids': [(6, 0, [tag.id])],
        })
        scrap.action_validate()
        self.assertEqual(scrap.state, 'done')
        self.assertAlmostEqual(
            abs(sum(scrap.move_ids.mapped('value'))), 20.0, places=2)
        self.assertAlmostEqual(scrap.mcc_scrap_valuation, 20.0, places=2)

    # -- UAT 6: unbuild -------------------------------------------------
    def test_unbuild_returned_material_and_labor(self):
        mo = self._produce(self.fg_book, self.bom_fg, actual_minutes=60.0)
        unbuild = self.env['mrp.unbuild'].create({
            'product_id': self.fg_book.id, 'product_qty': 1.0,
            'mo_id': mo.id, 'company_id': self.company.id,
        })
        unbuild.action_validate()
        self.assertEqual(unbuild.state, 'done')
        # Labor of the original MO is shown, separately, not recovered.
        self.assertAlmostEqual(
            unbuild.mcc_original_labor_cost, 25.0, places=2)
        # Returned material = the components back in stock at their
        # valuation: WIP-BOOK 129.30 + Cover 0.40 (NOT the old 0.0).
        self.assertAlmostEqual(
            unbuild.mcc_returned_material_value, 129.70, places=2)

    # -- UAT 8: safety invariant ----------------------------------------
    def test_reads_create_no_entries_or_moves(self):
        mo = self._produce(self.wip_paper, self.bom_paper,
                           actual_minutes=60.0)
        Move = self.env['account.move']
        StockMove = self.env['stock.move']
        before_moves = Move.search_count([])
        before_stock_moves = StockMove.search_count([])
        before_value = sum(StockMove.search([]).mapped('value'))
        # Read every analytical field on every covered model.
        _ = (mo.mcc_standard_labor_cost, mo.mcc_actual_labor_cost,
             mo.mcc_labor_variance, mo.mcc_planned_material_cost,
             mo.mcc_actual_material_cost, mo.mcc_actual_total_cost,
             mo.mcc_actual_unit_cost, mo.mcc_cost_variance,
             mo.mcc_output_valuation)
        wo = mo.workorder_ids[0]
        _ = (wo.mcc_standard_duration_hours, wo.mcc_actual_duration_hours,
             wo.mcc_hourly_rate, wo.mcc_standard_labor_cost,
             wo.mcc_actual_labor_cost, wo.mcc_time_variance_hours,
             wo.mcc_labor_variance)
        self.assertEqual(Move.search_count([]), before_moves)
        self.assertEqual(StockMove.search_count([]), before_stock_moves)
        self.assertAlmostEqual(
            sum(StockMove.search([]).mapped('value')), before_value,
            places=2)

    # -- Item 7: scrap reason + journal + by-product/waste costs -----
    def _goods_product(self, name, price):
        goods = self.env['product.category'].search(
            [('property_valuation', '=', 'real_time')], limit=1)
        self.assertTrue(goods, 'a real-time category must exist')
        return self.env['product.product'].create({
            'name': name, 'is_storable': True,
            'standard_price': price, 'categ_id': goods.id,
        })

    def test_scrap_reason_required_and_journal_posted(self):
        product = self._goods_product('MCC Scrap Journal', 10.0)
        quant = self.env['stock.quant'].create({
            'product_id': product.id, 'location_id': self.stock_loc.id,
            'inventory_quantity': 10.0,
        })
        quant.action_apply_inventory()
        scrap = self.env['stock.scrap'].create({
            'product_id': product.id, 'scrap_qty': 2.0,
            'location_id': self.stock_loc.id,
            'company_id': self.company.id,
        })
        with self.assertRaises(UserError):
            scrap.action_validate()
        tag = self.env['stock.scrap.reason.tag'].search(
            [('name', '=', 'Damaged')], limit=1)
        self.assertTrue(tag, 'seeded scrap reason tags must exist')
        scrap.scrap_reason_tag_ids = [(6, 0, [tag.id])]
        scrap.action_validate()
        self.assertEqual(scrap.state, 'done')
        self.assertAlmostEqual(scrap.mcc_scrap_valuation, 20.0, places=2)
        move = scrap.mcc_account_move_id
        self.assertTrue(move, 'real-time scrap must post a journal')
        self.assertEqual(move.state, 'posted')
        self.assertAlmostEqual(
            sum(move.line_ids.mapped('debit')), 20.0, places=2)
        self.assertAlmostEqual(
            sum(move.line_ids.mapped('credit')), 20.0, places=2)
        debit = move.line_ids.filtered(lambda l: l.debit)
        self.assertEqual(debit.account_id.code, '610100')

    def test_byproduct_allocation_and_waste_cost(self):
        comp = self._goods_product('MCC BP Comp', 10.0)
        fin = self._goods_product('MCC BP Fin', 0.0)
        byp = self._goods_product('MCC BP By', 0.0)
        quant = self.env['stock.quant'].create({
            'product_id': comp.id, 'location_id': self.stock_loc.id,
            'inventory_quantity': 100.0,
        })
        quant.action_apply_inventory()
        bom = self.env['mrp.bom'].create({
            'product_tmpl_id': fin.product_tmpl_id.id,
            'product_qty': 1.0, 'type': 'normal',
            'bom_line_ids': [(0, 0, {
                'product_id': comp.id, 'product_qty': 2.0})],
            'byproduct_ids': [(0, 0, {
                'product_id': byp.id, 'product_qty': 1.0,
                'cost_share': 20.0})],
        })
        mo = self.env['mrp.production'].create({
            'product_id': fin.id, 'product_qty': 10.0,
            'bom_id': bom.id, 'company_id': self.company.id,
        })
        mo.action_confirm()
        mo.button_mark_done()
        self.assertEqual(mo.state, 'done')
        # Material 200; by-product takes 20% = 40; finished 160.
        self.assertAlmostEqual(mo.mcc_actual_material_cost, 200.0, places=2)
        self.assertAlmostEqual(mo.mcc_byproduct_valuation, 40.0, places=2)
        self.assertAlmostEqual(mo.mcc_finished_valuation, 160.0, places=2)
        self.assertAlmostEqual(mo.mcc_output_valuation, 200.0, places=2)
        self.assertAlmostEqual(mo.mcc_actual_unit_cost, 16.0, places=2)
        # Waste: scrap 3 components against the MO.
        tag = self.env['stock.scrap.reason.tag'].search(
            [('name', '=', 'Manufacturing waste')], limit=1)
        self.assertTrue(tag)
        scrap = self.env['stock.scrap'].create({
            'product_id': comp.id, 'scrap_qty': 3.0,
            'location_id': self.stock_loc.id,
            'production_id': mo.id,
            'company_id': self.company.id,
            'scrap_reason_tag_ids': [(6, 0, [tag.id])],
        })
        scrap.action_validate()
        self.assertAlmostEqual(mo.mcc_scrap_qty, 3.0, places=2)
        self.assertAlmostEqual(mo.mcc_scrap_cost, 30.0, places=2)
        # Net = 200 + 30 waste - 40 by-product = 190 -> unit 19.
        self.assertAlmostEqual(mo.mcc_net_total_cost, 190.0, places=2)
        self.assertAlmostEqual(mo.mcc_actual_unit_cost, 19.0, places=2)
