# SPDX-License-Identifier: LGPL-3.0-or-later
import re

from odoo.exceptions import UserError
from odoo.tests import HttpCase, TransactionCase, tagged


@tagged("post_install", "-at_install")
class TestEsyPasswordPolicy(TransactionCase):
    """Login security (19.0.6.1.0): the «more than 8 characters»
    password rule is enforced in _set_password — the funnel every
    password set passes through — and the force-change flag follows
    the owner's rule (default on for new accounts, set by an admin
    password reset, never set by changing your own password)."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.Users = cls.env["res.users"]
        cls.internal = [(6, 0, [cls.env.ref("base.group_user").id])]

    def _create(self, login, password):
        return self.Users.create(
            {
                "name": login,
                "login": login,
                "password": password,
                "group_ids": self.internal,
            }
        )

    def test_eight_characters_rejected_on_create(self):
        with self.assertRaises(UserError):
            self._create("esy_pw8", "12345678")

    def test_nine_characters_accepted_on_create(self):
        user = self._create("esy_pw9", "123456789")
        self.assertTrue(user.id)

    def test_eight_characters_rejected_on_write(self):
        user = self._create("esy_pwwrite", "LongEnough1")
        with self.assertRaises(UserError):
            user.write({"password": "12345678"})

    def test_flag_defaults_true_for_new_user(self):
        user = self._create("esy_flag_default", "LongEnough1")
        self.assertTrue(user.esy_force_password_change)

    def test_admin_wizard_sets_flag_and_policy_applies(self):
        target = self._create("esy_flag_wizard", "LongEnough1")
        target.write({"esy_force_password_change": False})
        wizard = self.env["change.password.wizard"].create(
            {
                "user_ids": [
                    (
                        0,
                        0,
                        {
                            "user_id": target.id,
                            "user_login": target.login,
                            "new_passwd": "BrandNew99",
                        },
                    )
                ]
            }
        )
        wizard.change_password_button()
        target.invalidate_recordset(["esy_force_password_change"])
        self.assertTrue(target.esy_force_password_change)
        # The wizard path also passes the length funnel.
        wizard2 = self.env["change.password.wizard"].create(
            {
                "user_ids": [
                    (
                        0,
                        0,
                        {
                            "user_id": target.id,
                            "user_login": target.login,
                            "new_passwd": "12345678",
                        },
                    )
                ]
            }
        )
        with self.assertRaises(UserError):
            wizard2.change_password_button()

    def test_admin_wizard_self_line_does_not_flag(self):
        admin = self.env.user
        admin.write({"esy_force_password_change": False})
        wizard = self.env["change.password.wizard"].create(
            {
                "user_ids": [
                    (
                        0,
                        0,
                        {
                            "user_id": admin.id,
                            "user_login": admin.login,
                            "new_passwd": "AdminNew99",
                        },
                    )
                ]
            }
        )
        wizard.change_password_button()
        admin.invalidate_recordset(["esy_force_password_change"])
        self.assertFalse(admin.esy_force_password_change)


@tagged("post_install", "-at_install")
class TestEsyForcePasswordChangeHttp(HttpCase):
    """The gate through the real login path: a flagged user who
    logs in is bounced to the change screen from any app URL,
    changes the password there, and walks into the system with the
    flag cleared — no second bounce at the next login."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.gated = cls.env["res.users"].create(
            {
                "name": "Gated User",
                "login": "esy_gated",
                "password": "TempPass99",
                "group_ids": [(6, 0, [cls.env.ref("base.group_user").id])],
            }
        )
        assert cls.gated.esy_force_password_change

    def test_forced_change_flow(self):
        self.authenticate("esy_gated", "TempPass99")
        # Direct app URL bounces to the change screen.
        res = self.url_open("/odoo")
        self.assertIn("/odoo_esy/force_password_change", res.url)
        page = res.text
        csrf = re.search(r'name="csrf_token"[^>]*value="([^"]+)"', page)
        if not csrf:
            csrf = re.search(r'value="([^"]+)"[^>]*name="csrf_token"', page)
        self.assertTrue(csrf, "change screen carries a csrf token")
        # Same password as the current one is rejected.
        res = self.url_open(
            "/odoo_esy/force_password_change",
            data={
                "csrf_token": csrf.group(1),
                "new_password": "TempPass99",
                "confirm_password": "TempPass99",
            },
        )
        self.assertIn("/odoo_esy/force_password_change", res.url)
        # A valid, different, 9+ password clears the gate.
        res = self.url_open(
            "/odoo_esy/force_password_change",
            data={
                "csrf_token": csrf.group(1),
                "new_password": "MyOwnPass99",
                "confirm_password": "MyOwnPass99",
            },
        )
        self.assertNotIn("/odoo_esy/force_password_change", res.url)
        self.gated.invalidate_recordset(["esy_force_password_change"])
        self.assertFalse(self.gated.esy_force_password_change)
        # Still logged in (no new login needed) and no more bouncing.
        res = self.url_open("/odoo")
        self.assertNotIn("/odoo_esy/force_password_change", res.url)
        self.assertEqual(res.status_code, 200)
