# -*- coding: utf-8 -*-
from odoo.exceptions import UserError
from odoo.tests import TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestReportsHub(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.Entry = cls.env['esy.report.entry']
        cls.Sector = cls.env['esy.report.sector']

    def _entry(self, xmlid):
        return self.env.ref(xmlid)

    # -- seeding ------------------------------------------------------
    def test_seed_counts(self):
        self.assertEqual(self.Sector.search_count([]), 14)
        self.assertEqual(self.Entry.search_count([]), 75)

    def test_seed_entry_shape(self):
        entry = self._entry('esy_reports_hub.entry_acc_customer_statement')
        self.assertEqual(
            entry.action_xmlid,
            'flousflow_accounting.flousflow_account_report_customer_statement_action')
        self.assertEqual(
            entry.sector_id,
            self._entry('esy_reports_hub.sector_accounting'))
        # names are translatable: English source + Arabic translation
        self.assertEqual(
            entry.sector_id.with_context(lang='en_US').name,
            'Accounting & Finance')
        self.assertEqual(
            entry.sector_id.with_context(lang='ar_001').name,
            'المحاسبة والمالية')

    # -- opening cards -------------------------------------------------
    def test_open_window_card(self):
        entry = self._entry('esy_reports_hub.entry_sales_analysis')
        action = entry.action_open()
        self.assertEqual(action['type'], 'ir.actions.act_window')
        self.assertEqual(action['res_model'], 'sale.report')

    def test_open_report_card_opens_records_screen(self):
        entry = self._entry('esy_reports_hub.entry_pay_payslip_pdf')
        self.assertEqual(entry.action_kind, 'report')
        action = entry.action_open()
        self.assertEqual(action['type'], 'ir.actions.act_window')
        self.assertEqual(action['res_model'], 'mhr.payslip')

    def test_open_client_card(self):
        entry = self._entry('esy_reports_hub.entry_stock_valuation')
        self.assertEqual(entry.action_kind, 'client')
        action = entry.action_open()
        self.assertEqual(action['type'], 'ir.actions.client')

    # -- visibility ----------------------------------------------------
    def test_bogus_xmlid_hidden(self):
        entry = self.Entry.create({
            'name': 'بطاقة وهمية للاختبار',
            'sector_id': self._entry('esy_reports_hub.sector_accounting').id,
            'action_xmlid': 'no_such_module.no_such_action',
        })
        self.assertFalse(entry.available)
        self.assertFalse(entry._is_visible_to(self.env.user))

    def test_uninstalled_module_entry_hidden(self):
        """On a database without poultry_farm, farm cards never show.
        (If poultry IS installed here, the entry must resolve instead.)"""
        farm = self._entry('esy_reports_hub.entry_farm_dashboard')
        poultry_action = self.env.ref(
            'poultry_farm.action_poultry_dashboard',
            raise_if_not_found=False)
        if not poultry_action:
            self.assertFalse(farm.available)
        else:
            self.assertTrue(farm._resolve_action())

    def test_restricted_user_cannot_see_or_open_saas(self):
        restricted = self.env['res.users'].create({
            'name': 'Hub Restricted Probe',
            'login': 'hub_restricted_probe',
            'group_ids': [(6, 0, [self.env.ref('base.group_user').id])],
        })
        saas = self._entry('esy_reports_hub.entry_saas_operations')
        self.assertFalse(saas.with_user(restricted)._is_visible_to(restricted))
        with self.assertRaises(UserError):
            saas.with_user(restricted).action_open()

    def test_plain_user_sees_open_action(self):
        """Positive control: an action with no groups on a model every
        internal user can read (res.partner) is visible to a plain user."""
        restricted = self.env['res.users'].create({
            'name': 'Hub Plain Probe',
            'login': 'hub_plain_probe',
            'group_ids': [(6, 0, [self.env.ref('base.group_user').id])],
        })
        entry = self.Entry.create({
            'name': 'بطاقة شركاء للاختبار',
            'sector_id': self._entry('esy_reports_hub.sector_accounting').id,
            'action_xmlid': 'base.action_partner_form',
        })
        self.assertTrue(entry.with_user(restricted)._is_visible_to(restricted))

    def test_group_gate_isolates(self):
        """An action carrying a group the plain user lacks must hide its
        card even when the user CAN read the underlying model
        (res.partner) — this isolates the action-groups gate itself."""
        action = self.env['ir.actions.act_window'].create({
            'name': 'Grouped Partner Probe',
            'res_model': 'res.partner',
            'view_mode': 'list,form',
            'group_ids': [(6, 0, [self.env.ref('base.group_system').id])],
        })
        self.env['ir.model.data'].create({
            'module': 'esy_reports_hub',
            'name': 'test_grouped_action',
            'model': 'ir.actions.act_window',
            'res_id': action.id,
        })
        entry = self.Entry.create({
            'name': 'بطاقة مجمّعة للاختبار',
            'sector_id': self._entry('esy_reports_hub.sector_accounting').id,
            'action_xmlid': 'esy_reports_hub.test_grouped_action',
        })
        plain = self.env['res.users'].create({
            'name': 'Hub Group Probe',
            'login': 'hub_group_probe',
            'group_ids': [(6, 0, [self.env.ref('base.group_user').id])],
        })
        self.assertFalse(entry.with_user(plain)._is_visible_to(plain))
        self.assertTrue(entry._is_visible_to(self.env.user))

    # -- farm stock-movement action ------------------------------------
    def test_farm_action_ensure(self):
        locations = [self.env.ref(x, raise_if_not_found=False) for x in (
            'poultry_farm.stock_location_consumption',
            'poultry_farm.stock_location_production')]
        result = self.Entry._ensure_farm_stock_action()
        if not all(locations):
            self.assertFalse(result)
            self.assertFalse(self.env.ref(
                'esy_reports_hub.action_farm_stock_moves',
                raise_if_not_found=False))
            return
        self.assertTrue(result)
        action = self.env.ref('esy_reports_hub.action_farm_stock_moves')
        self.assertEqual(action.res_model, 'stock.move.line')
        loc_ids = [loc.id for loc in locations]
        domain = eval(action.domain)
        self.assertIn(('location_dest_id', 'in', loc_ids), domain)
        self.assertIn(('location_id', 'in', loc_ids), domain)
        # the hub entry resolves to it and is visible to an admin
        entry = self._entry('esy_reports_hub.entry_farm_stock_moves')
        self.assertTrue(entry.available)
