# -*- coding: utf-8 -*-
from datetime import timedelta

from odoo import fields
from odoo.tests import TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestPoultryCycle(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company
        cls.warehouse = cls.env['stock.warehouse'].search(
            [('company_id', '=', cls.company.id)], limit=1)
        cls.stock_loc = cls.warehouse.lot_stock_id
        cls.partner = cls.env['res.partner'].create({
            'name': 'Test Chick Supplier & Buyer',
        })
        cls.house = cls.env['poultry.house'].create({
            'name': 'Test House 1',
            'house_type': 'broiler',
            'capacity': 5000,
        })
        uom_kg = cls.env.ref('uom.product_uom_kgm')
        cls.feed = cls.env['product.product'].create({
            'name': 'Test Starter Feed',
            'type': 'consu',
            'is_storable': True,
            'uom_id': uom_kg.id,
            'standard_price': 2.0,
        })
        cls.env['stock.quant']._update_available_quantity(
            cls.feed, cls.stock_loc, 5000)
        cls.vaccine = cls.env['product.product'].create({
            'name': 'Test Gumboro Vaccine',
            'type': 'consu',
            'is_storable': True,
            'standard_price': 50.0,
        })
        cls.env['stock.quant']._update_available_quantity(
            cls.vaccine, cls.stock_loc, 10)

    def _stock_qty(self, product):
        return product.with_company(self.company.id).qty_available

    def test_full_broiler_cycle(self):
        today = fields.Date.today()
        placement = today - timedelta(days=9)
        program = self.env.ref('poultry_farm.program_broiler')
        flock = self.env['poultry.flock'].create({
            'house_id': self.house.id,
            'flock_type': 'broiler',
            'breed': 'Ross 308',
            'supplier_id': self.partner.id,
            'placement_date': placement,
            'initial_count': 1000,
            'chick_unit_price': 1.5,
            'program_id': program.id,
        })
        self.assertAlmostEqual(flock.chick_cost, 1500.0)
        flock.action_place()
        self.assertEqual(flock.state, 'growing')
        self.assertEqual(self.house.state, 'occupied')

        # Vaccination program generates the seeded events.
        flock.action_apply_program()
        self.assertEqual(len(flock.event_ids), 6)
        gumboro = flock.event_ids.filtered(
            lambda e: e.age_days == 14)
        self.assertEqual(len(gumboro), 1)
        self.assertEqual(
            gumboro.due_date, placement + timedelta(days=14))

        # 10 days of logs: 2 deaths/day, 60 kg starter feed/day.
        for i in range(10):
            log = self.env['poultry.daily.log'].create({
                'flock_id': flock.id,
                'date': placement + timedelta(days=i),
                'mortality': 2,
                'water_litres': 200,
            })
            self.env['poultry.daily.log.feed'].create({
                'log_id': log.id,
                'product_id': self.feed.id,
                'phase': 'starter',
                'qty': 60,
            })
        flock.invalidate_recordset()
        self.assertEqual(flock.mortality_total, 20)
        self.assertAlmostEqual(flock.mortality_pct, 2.0)
        self.assertEqual(flock.current_birds, 980)
        self.assertAlmostEqual(flock.feed_total_kg, 600.0)
        self.assertAlmostEqual(flock.feed_cost, 1200.0)
        # Feed really left the warehouse.
        self.assertAlmostEqual(self._stock_qty(self.feed), 4400.0)

        # Vaccination done with a stock product: stock + cost move.
        gumboro.write({'product_id': self.vaccine.id, 'dose_qty': 1})
        gumboro.action_mark_done()
        self.assertEqual(gumboro.state, 'done')
        self.assertAlmostEqual(gumboro.cost, 50.0)
        self.assertAlmostEqual(self._stock_qty(self.vaccine), 9.0)
        flock.invalidate_recordset()
        self.assertAlmostEqual(flock.vacc_cost, 50.0)

        # Weighing at day 9: 50 birds sample, 30 kg total -> 0.6 kg avg.
        weighing = self.env['poultry.weighing'].create({
            'flock_id': flock.id,
            'date': today,
            'sample_count': 50,
            'total_weight_kg': 30,
        })
        self.assertAlmostEqual(weighing.avg_weight_kg, 0.6)
        self.assertAlmostEqual(
            weighing.adg_g, (0.6 - 0.045) * 1000.0 / 9.0, places=1)
        flock.invalidate_recordset()
        self.assertAlmostEqual(flock.latest_avg_weight_kg, 0.6)
        gain = 980 * 0.6 - 1000 * 0.045
        self.assertAlmostEqual(flock.fcr, 600.0 / gain, places=2)
        self.assertGreater(flock.epef, 100.0)

        # Partial live-bird sale of 400 birds through the wizard.
        wizard = self.env['poultry.sale.wizard'].create({
            'flock_id': flock.id,
            'partner_id': self.partner.id,
            'date': today,
            'count': 400,
            'weight_mode': 'total',
            'total_weight_kg': 240,
            'price_per_kg': 3.0,
        })
        action = wizard.action_confirm_sale()
        order = self.env['sale.order'].browse(action['res_id'])
        self.assertEqual(order.state, 'sale')
        self.assertAlmostEqual(order.amount_untaxed, 720.0)
        flock.invalidate_recordset()
        self.assertEqual(flock.sold_count, 400)
        self.assertEqual(flock.current_birds, 580)
        self.assertEqual(flock.state, 'selling')
        self.assertAlmostEqual(flock.revenue_total, 720.0)

        # Manual expenses then close: P&L arithmetic must be exact.
        self.env['poultry.flock.expense'].create({
            'flock_id': flock.id, 'date': today,
            'expense_type': 'fuel', 'amount': 100.0,
        })
        self.env['poultry.flock.expense'].create({
            'flock_id': flock.id, 'date': today,
            'expense_type': 'labour', 'amount': 200.0,
        })
        flock.action_close()
        self.assertEqual(flock.state, 'closed')
        self.assertEqual(self.house.state, 'cleaning')
        flock.invalidate_recordset()
        expected_cost = 1500.0 + 1200.0 + 50.0 + 300.0
        self.assertAlmostEqual(flock.total_cost, expected_cost)
        self.assertAlmostEqual(flock.profit, 720.0 - expected_cost)
        self.assertAlmostEqual(
            flock.cost_per_kg, expected_cost / 240.0, places=2)
        self.assertAlmostEqual(
            flock.cost_per_bird, expected_cost / 1000.0)

    def test_layer_eggs_and_hen_day(self):
        today = fields.Date.today()
        house = self.env['poultry.house'].create({
            'name': 'Test Layer House',
            'house_type': 'layer',
            'capacity': 2000,
        })
        flock = self.env['poultry.flock'].create({
            'house_id': house.id,
            'flock_type': 'layer',
            'placement_date': today - timedelta(days=150),
            'initial_count': 500,
            'chick_unit_price': 2.0,
        })
        flock.action_place()
        egg = self.env.ref(
            'poultry_farm.product_egg').product_variant_id
        before = self._stock_qty(egg)
        self.env['poultry.daily.log'].create({
            'flock_id': flock.id,
            'date': today,
            'eggs_collected': 450,
            'eggs_broken': 5,
        })
        self.assertAlmostEqual(self._stock_qty(egg) - before, 450.0)
        flock.invalidate_recordset()
        self.assertEqual(flock.egg_total, 450)
        self.assertAlmostEqual(flock.hen_day_pct, 90.0)

    def test_feed_forecast(self):
        # Reuse the feed consumed by the broiler cycle test data path:
        # create a fresh short consumption so the forecast sees it.
        today = fields.Date.today()
        house = self.env['poultry.house'].create({
            'name': 'Forecast House', 'house_type': 'broiler',
            'capacity': 1000,
        })
        flock = self.env['poultry.flock'].create({
            'house_id': house.id,
            'flock_type': 'broiler',
            'placement_date': today,
            'initial_count': 100,
            'chick_unit_price': 1.0,
        })
        flock.action_place()
        log = self.env['poultry.daily.log'].create({
            'flock_id': flock.id, 'date': today, 'mortality': 0,
        })
        self.env['poultry.daily.log.feed'].create({
            'log_id': log.id, 'product_id': self.feed.id,
            'phase': 'starter', 'qty': 70,
        })
        forecast = self.env['poultry.feed.forecast'].create({})
        line = forecast.line_ids.filtered(
            lambda l: l.product_id == self.feed)
        self.assertTrue(line)
        self.assertAlmostEqual(line.avg_daily_kg, 10.0)
        self.assertGreater(line.days_left, 0)
        self.assertEqual(line.state, 'ok')
