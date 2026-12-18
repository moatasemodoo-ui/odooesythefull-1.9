# -*- coding: utf-8 -*-
from odoo.tests.common import TransactionCase


class TestDashboard(TransactionCase):
    # (source model, flag) — the flag must mirror model availability in
    # BOTH kinds of runs: standalone (only base+web installed) and the
    # combined gate (the whole suite installed).
    BLOCKS = [
        ("sale.order", "has_sales"),
        ("account.move.line", "has_finance"),
        ("stock.quant", "has_stock"),
        ("crm.lead", "has_crm"),
        ("flousflow.whatsapp.conversation", "has_whatsapp"),
        ("hr.employee", "has_hr"),
    ]

    def test_snapshot_matches_installed_apps(self):
        dashboard = self.env["esy.dashboard"].create({})
        self.assertEqual(dashboard.company_id, self.env.company)
        self.assertTrue(dashboard.refreshed_at)
        for model_name, flag in self.BLOCKS:
            self.assertEqual(
                getattr(dashboard, flag),
                model_name in self.env,
                "%s must mirror the presence of %s" % (flag, model_name),
            )

    def test_refresh_returns_same_record(self):
        dashboard = self.env["esy.dashboard"].create({})
        action = dashboard.action_refresh()
        self.assertEqual(action["res_model"], "esy.dashboard")
        self.assertEqual(action["res_id"], dashboard.id)

    def test_open_dashboard_materialises_record(self):
        action = self.env["esy.dashboard"].action_open_dashboard()
        record = self.env["esy.dashboard"].browse(action["res_id"])
        self.assertTrue(record.exists())
        self.assertEqual(record.display_name, "ESY Executive Dashboard")
