# -*- coding: utf-8 -*-
"""Package guard: company manager cannot escape the purchased package."""
from odoo.exceptions import AccessError
from odoo.tests import TransactionCase, tagged


@tagged("post_install", "-at_install")
class TestPackageGuard(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company_manager_group = cls.env.ref(
            "esy_saas_agent.group_company_manager")
        cls.sale_group = cls.env.ref("sales_team.group_sale_salesman")
        cls.system_group = cls.env.ref("base.group_system")
        cls.manager = cls.env["res.users"].create({
            "name": "Company Manager (test)",
            "login": "company_manager_test",
            "group_ids": [(6, 0, [
                cls.env.ref("base.group_user").id,
                cls.company_manager_group.id,
                cls.sale_group.id,
            ])],
        })

    def test_manager_has_no_system_group(self):
        self.assertNotIn(self.system_group, self.manager.all_group_ids)

    def test_module_install_refused(self):
        module = self.env["ir.module.module"].search(
            [("state", "=", "uninstalled")], limit=1)
        if not module:
            self.skipTest("no uninstalled module available")
        with self.assertRaises(AccessError):
            module.with_user(self.manager).button_immediate_install()

    def test_module_state_write_refused(self):
        module = self.env["ir.module.module"].search([], limit=1)
        with self.assertRaises(AccessError):
            module.with_user(self.manager).write({"state": "to install"})

    def test_self_grant_system_group_refused(self):
        with self.assertRaises(AccessError):
            self.manager.with_user(self.manager).write({
                "group_ids": [(4, self.system_group.id)],
            })

    def test_grant_group_not_held_refused(self):
        mrp_group = self.env.ref("base.group_erp_manager")
        with self.assertRaises(AccessError):
            self.env["res.users"].with_user(self.manager).create({
                "name": "Escalation attempt",
                "login": "escalation_attempt_test",
                "group_ids": [(6, 0, [
                    self.env.ref("base.group_user").id,
                    mrp_group.id,
                ])],
            })

    def test_create_user_inside_package_allowed(self):
        user = self.env["res.users"].with_user(self.manager).create({
            "name": "Sales user (test)",
            "login": "sales_user_test",
            "group_ids": [(6, 0, [
                self.env.ref("base.group_user").id,
                self.sale_group.id,
            ])],
        })
        self.assertTrue(user.id)

    def test_system_user_untouchable(self):
        admin = self.env.ref("base.user_admin")
        with self.assertRaises(AccessError):
            admin.with_user(self.manager).write({"name": "Hacked"})

    def test_security_models_readonly(self):
        with self.assertRaises(AccessError):
            self.sale_group.with_user(self.manager).write({
                "implied_ids": [(4, self.system_group.id)],
            })
