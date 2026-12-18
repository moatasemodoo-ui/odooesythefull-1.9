# -*- coding: utf-8 -*-
from datetime import date, timedelta

from odoo.tests.common import TransactionCase


class TestSaasManager(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.Package = cls.env["esy.saas.package"]
        cls.Tenant = cls.env["esy.saas.tenant"]
        cls.basic = cls.Package.search([("code", "=", "basic")], limit=1)
        cls.commercial = cls.Package.search(
            [("code", "=", "commercial")], limit=1)
        cls.full = cls.Package.search([("code", "=", "full")], limit=1)

    def test_packages_seeded_cumulative(self):
        self.assertTrue(self.basic and self.commercial and self.full)
        basic = self.basic.get_module_list()
        commercial = self.commercial.get_module_list()
        full = self.full.get_module_list()
        self.assertEqual(len(basic), 6)
        # 2026-11-27: esy_ai joined commercial + full (owner order:
        # AI is a headline differentiator, not in basic).
        # 2026-11-28: esy_documents joined ALL packages (basic utility).
        # 2026-11-29: esy_ai DELETED from the tree (owner order); the
        # ported esy_ai_assistant replaces it and is in no package.
        # 2026-11-30: odoo_gpt_chat DELETED from the tree and from the
        # full package (owner order) — full drops 20 -> 19.
        self.assertEqual(len(commercial), 12)
        self.assertEqual(len(full), 19)
        # Cumulative: each tier strictly contains the previous one.
        self.assertTrue(set(basic) < set(commercial))
        self.assertTrue(set(commercial) < set(full))
        # Exclusions from the packages doc.
        for excluded in ("web_dark_mode", "whatsapp_connector",
                         "mohammed_whatsapp_community",
                         "mohammed_whatsapp_enterprise",
                         "odoo_whatsapp_integration",
                         "esy_saas_agent", "esy_saas_manager"):
            self.assertNotIn(excluded, full)
        # User limits per the provider's pricing decision.
        self.assertEqual(self.basic.max_users, 3)
        self.assertEqual(self.commercial.max_users, 10)
        self.assertEqual(self.full.max_users, 0)

    def test_compute_diff(self):
        diff = self.Package.compute_diff(
            ["a", "b", "c"], ["b", "c", "d", "e"])
        self.assertEqual(diff["to_install"], ["d", "e"])
        self.assertEqual(diff["to_remove"], ["a"])
        # Universe bound: core/dependency modules present in a real
        # installed snapshot (account, mail) are never removal
        # candidates, while genuine package extras still are.
        diff = self.Package.compute_diff(
            ["account", "mail"] + self.commercial.get_module_list(),
            self.basic.get_module_list(),
            universe=self.Package.package_universe())
        self.assertNotIn("account", diff["to_remove"])
        self.assertNotIn("mail", diff["to_remove"])
        self.assertIn("flousflow_whatsapp", diff["to_remove"])
        # Upgrade basic -> commercial installs exactly the 6 additions
        # (esy_ai was the 7th until its deletion on 2026-11-29;
        # esy_documents is in both tiers since 2026-11-28, so it
        # cancels out of the diff).
        diff = self.Package.compute_diff(
            self.basic.get_module_list(),
            self.commercial.get_module_list())
        self.assertEqual(len(diff["to_install"]), 6)
        self.assertEqual(diff["to_remove"], [])
        self.assertIn("flousflow_whatsapp", diff["to_install"])
        # Downgrade full -> basic removes exactly the 13 extras
        # (esy_ai was the 15th until its deletion on 2026-11-29;
        # odoo_gpt_chat was the 14th until its deletion on 2026-11-30;
        # esy_documents is in both tiers since 2026-11-28, so it
        # cancels out of the diff).
        diff = self.Package.compute_diff(
            self.full.get_module_list(), self.basic.get_module_list())
        self.assertEqual(len(diff["to_remove"]), 13)
        self.assertEqual(diff["to_install"], [])

    def test_tenant_days_remaining(self):
        today = date.today()
        tenant = self.Tenant.create({
            "name": "Acme", "subdomain": "acme-test",
            "package_id": self.basic.id, "state": "active",
            "expiry_date": today + timedelta(days=5),
        })
        self.assertEqual(tenant.db_name, "acme-test")
        self.assertEqual(tenant.days_remaining, 5)
        self.assertTrue(tenant.expiring_soon)
        tenant.expiry_date = today + timedelta(days=40)
        self.assertFalse(tenant.expiring_soon)
        tenant.expiry_date = today - timedelta(days=3)
        self.assertEqual(tenant.days_remaining, -3)
        self.assertFalse(tenant.expiring_soon)

    def test_provision_command_trial_uses_full(self):
        tenant = self.Tenant.create({
            "name": "Beta Co", "subdomain": "beta-test",
            "package_id": self.basic.id, "start_as": "trial",
            "admin_email": "owner@beta.example",
        })
        self.assertIn("--package full", tenant.provision_command)
        self.assertIn("--days 14", tenant.provision_command)
        self.assertIn("--db beta-test", tenant.provision_command)
        tenant.start_as = "active"
        self.assertIn("--package basic", tenant.provision_command)
        self.assertIn("--days 365", tenant.provision_command)

    def test_cron_flips_expired(self):
        today = date.today()
        tenant = self.Tenant.create({
            "name": "Old Co", "subdomain": "old-test",
            "package_id": self.basic.id, "state": "active",
            "expiry_date": today - timedelta(days=30),
            "grace_days": 7,
        })
        self.Tenant._cron_refresh_states()
        self.assertEqual(tenant.state, "expired")
