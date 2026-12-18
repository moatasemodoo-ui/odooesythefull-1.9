# -*- coding: utf-8 -*-
from odoo.exceptions import AccessError, ValidationError
from odoo.tests.common import TransactionCase


class TestSaasSectors(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.Package = cls.env["esy.saas.package"]
        cls.Sector = cls.env["esy.saas.sector"]
        cls.Tenant = cls.env["esy.saas.tenant"]
        cls.basic = cls.Package.search([("code", "=", "basic")], limit=1)

    def test_catalogue_seeded_and_disjoint(self):
        sectors = self.Sector.search([])
        self.assertEqual(len(sectors), 9)
        modules = set(sectors.mapped("module_name"))
        self.assertEqual(modules, {
            "carpentry_workshop", "construction_real_estate",
            "travel_tourism", "international_procurement",
            "poultry_farm", "supermarket_management", "esy_payroll",
            "esy_signature", "esy_ai_assistant",
        })
        # The sector layer and the package layer are disjoint: no
        # sector module may ride inside any package (and vice versa
        # the package diff machinery can never touch a sector).
        universe = set(self.Package.package_universe())
        self.assertFalse(modules & universe)

    def test_sector_cannot_shadow_a_package_module(self):
        with self.assertRaises(ValidationError):
            self.Sector.create({
                "name": "Bogus", "module_name": "flousflow_accounting"})

    def test_provision_command_includes_sectors(self):
        poultry = self.Sector.search(
            [("module_name", "=", "poultry_farm")], limit=1)
        tenant = self.Tenant.create({
            "name": "Farm Co", "subdomain": "farm-test",
            "package_id": self.basic.id, "start_as": "active",
            "sector_ids": [(6, 0, [poultry.id])],
        })
        self.assertIn("--package basic", tenant.provision_command)
        self.assertIn("--sectors poultry_farm", tenant.provision_command)
        tenant.sector_ids = [(5, 0, 0)]
        self.assertNotIn("--sectors", tenant.provision_command)
        # Trials still run the full package, sectors included.
        tenant.write({
            "start_as": "trial",
            "sector_ids": [(6, 0, [poultry.id])],
        })
        self.assertIn("--package full", tenant.provision_command)
        self.assertIn("--sectors poultry_farm", tenant.provision_command)

    def test_sector_plan_and_status_from_snapshot(self):
        poultry = self.Sector.search(
            [("module_name", "=", "poultry_farm")], limit=1)
        carpentry = self.Sector.search(
            [("module_name", "=", "carpentry_workshop")], limit=1)
        tenant = self.Tenant.create({
            "name": "Mixed Co", "subdomain": "mixed-test",
            "package_id": self.basic.id, "state": "active",
            "sector_ids": [(6, 0, [poultry.id, carpentry.id])],
            # Synced snapshot: poultry installed, carpentry missing,
            # and an unticked sector (supermarket) present.
            "installed_modules":
                "account,poultry_farm,supermarket_management",
        })
        plan = tenant.get_sector_plan()
        self.assertEqual(plan["to_install"], ["carpentry_workshop"])
        self.assertEqual(plan["installed"], ["poultry_farm"])
        self.assertEqual(plan["unticked_installed"],
                         ["supermarket_management"])
        self.assertTrue(tenant.sector_pending)
        self.assertIn("poultry", tenant.sector_summary.lower())
        # sector_status is a language-sensitive compute: drop the
        # cached value and re-read under en_US to assert on the
        # source-language wording.
        tenant.invalidate_recordset(["sector_status"])
        status_en = tenant.with_context(lang="en_US").sector_status
        self.assertIn("NOT installed", status_en)
        self.assertIn("one-way", status_en)
        # Once the snapshot shows everything ticked installed, the
        # pending flag clears.
        tenant.installed_modules = (
            "account,carpentry_workshop,poultry_farm")
        self.assertFalse(tenant.sector_pending)

    def test_sector_dependency_closure_protects_downgrade(self):
        # esy_payroll depends on mohammed_hr, esy_signature on
        # esy_sale_contract: both must be inside the closure so a
        # package downgrade can never uninstall them from under an
        # active sector.
        closure = self.Sector.module_dependency_closure(["esy_payroll"])
        self.assertIn("esy_payroll", closure)
        self.assertIn("mohammed_hr", closure)
        closure = self.Sector.module_dependency_closure(["esy_signature"])
        self.assertIn("esy_sale_contract", closure)
        # A sector with no package-module dependencies stays clean.
        closure = self.Sector.module_dependency_closure(["poultry_farm"])
        self.assertNotIn("mohammed_hr", closure)
        self.assertFalse(
            closure & set(self.Package.package_universe()))

    def test_package_cannot_absorb_sector_module(self):
        # The disjointness constraint is mirrored on the package
        # side: editing a package's module list must not swallow a
        # sector module either.
        with self.assertRaises(ValidationError):
            self.basic.module_names = (
                (self.basic.module_names or "") + ",poultry_farm")

    def test_downgrade_protection_covers_unticked_installed(self):
        # Review blocker B1: a sector that was activated and later
        # UNTICKED is still installed (one-way) and may hold live
        # data — its dependencies must stay downgrade-protected even
        # with an empty ticked set.
        tenant = self.Tenant.create({
            "name": "Payroll Co", "subdomain": "payroll-test",
            "package_id": self.basic.id, "state": "active",
            "installed_modules": "account,esy_payroll,mohammed_hr",
        })
        self.assertFalse(tenant.sector_ids)
        protected = tenant._sector_protected_modules()
        self.assertIn("esy_payroll", protected)
        self.assertIn("mohammed_hr", protected)

    def test_sector_catalogue_denied_to_non_admin(self):
        user = self.env["res.users"].create({
            "name": "Outsider", "login": "outsider-sector",
            "group_ids": [(6, 0, [self.env.ref("base.group_user").id])],
        })
        with self.assertRaises(AccessError):
            self.Sector.with_user(user).search([])
        with self.assertRaises(AccessError):
            self.Tenant.with_user(user).search([])

    def test_sector_failed_flags_the_tenant(self):
        tenant = self.Tenant.create({
            "name": "Fail Co", "subdomain": "fail-test",
            "package_id": self.basic.id, "state": "active",
            "sector_failed": "poultry_farm: boom",
        })
        self.assertTrue(tenant.sector_pending)
        tenant.invalidate_recordset(["sector_status"])
        self.assertIn("LAST APPLY FAILED",
                      tenant.with_context(lang="en_US").sector_status)
