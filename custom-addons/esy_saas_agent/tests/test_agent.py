# -*- coding: utf-8 -*-
from datetime import date, timedelta

from odoo.exceptions import AccessDenied, UserError
from odoo.tests.common import TransactionCase


class TestSaasAgent(TransactionCase):
    @classmethod
    def _relax_orphan_not_null_columns(cls):
        """Same accommodation as esy_admin_tools' tests: during a
        scoped ``-u`` run, columns of not-yet-loaded modules (e.g.
        account's ``autopost_bills`` on res_partner) stay NOT NULL in
        the database while absent from the loaded model, so partner
        creation would fail for reasons unrelated to this suite."""
        cls.env.cr.execute(
            """
            SELECT column_name FROM information_schema.columns
             WHERE table_name = 'res_partner'
               AND is_nullable = 'NO'
               AND column_default IS NULL
            """
        )
        known = set(cls.env["res.partner"]._fields)
        for (column,) in cls.env.cr.fetchall():
            if column not in known:
                cls.env.cr.execute(
                    'ALTER TABLE res_partner ALTER COLUMN "%s" DROP NOT NULL'
                    % column
                )

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._relax_orphan_not_null_columns()
        cls.ICP = cls.env["ir.config_parameter"].sudo()
        cls.guard = cls.env["esy.saas.guard"]
        cls.tenant_user = cls.env["res.users"].create({
            "name": "Tenant User", "login": "tenant1",
            "password": "Tenant123!",
            # Contact creation rights so the read-only guard (not the
            # ACL) is what blocks this user during grace tests.
            "group_ids": [
                (4, cls.env.ref("base.group_user").id),
                (4, cls.env.ref("base.group_partner_manager").id)],
        })
        cls.provider_user = cls.env["res.users"].create({
            "name": "Provider", "login": "esy-admin",
            "password": "Provider123!",
            # Provisioning grants the provider the system group; the
            # partner-manager group here gives equivalent write reach
            # for these tests without making it a second superadmin.
            "group_ids": [
                (4, cls.env.ref("base.group_user").id),
                (4, cls.env.ref("base.group_partner_manager").id)],
        })
        cls.admin_partner = cls.env["res.users"].search(
            [("login", "=", "admin")], limit=1).partner_id

    # -- helpers ---------------------------------------------------------
    def _set_tenant(self, state="active", days=30, grace=7, max_users=0):
        today = date.today()
        self.ICP.set_param("esy_saas.state", state)
        self.ICP.set_param("esy_saas.plan", "basic")
        self.ICP.set_param(
            "esy_saas.expiry_date",
            (today + timedelta(days=days)).isoformat())
        self.ICP.set_param("esy_saas.grace_days", str(grace))
        self.ICP.set_param("esy_saas.max_users", str(max_users))
        self.ICP.set_param("esy_saas.provider_login", "esy-admin")
        self.ICP.set_param("esy_saas.tenant_admin_login", "admin")
        self.ICP.set_param("esy_saas.warn_stage", "")

    def _clear_tenant(self):
        for key in ("esy_saas.state", "esy_saas.plan", "esy_saas.expiry_date",
                    "esy_saas.grace_days", "esy_saas.max_users",
                    "esy_saas.provider_login", "esy_saas.tenant_admin_login",
                    "esy_saas.warn_stage", "esy_saas.days_left"):
            self.ICP.set_param(key, False)

    # -- no params = open (local installs) --------------------------------
    def test_no_params_means_open(self):
        self._clear_tenant()
        self.assertEqual(self.guard._status()["mode"], "open")
        self.assertTrue(self.guard.check_login_allowed(self.tenant_user))
        self.assertFalse(self.guard.is_readonly_for(self.tenant_user))
        tag = self.env["res.partner.category"].with_user(
            self.tenant_user).create({"name": "Free Tag"})
        self.assertTrue(tag.id)

    # -- healthy ----------------------------------------------------------
    def test_active_future_expiry_allows(self):
        self._set_tenant(state="active", days=30)
        self.assertTrue(self.guard.check_login_allowed(self.tenant_user))
        self.assertFalse(self.guard.is_readonly_for(self.tenant_user))

    def test_trial_future_expiry_allows(self):
        self._set_tenant(state="trial", days=14)
        status = self.guard._status()
        self.assertEqual(status["mode"], "ok")
        self.assertEqual(status["days_left"], 14)
        self.assertTrue(self.guard.check_login_allowed(self.tenant_user))

    # -- suspended --------------------------------------------------------
    def test_suspended_blocks_tenant_not_provider(self):
        self._set_tenant(state="suspended", days=30)
        with self.assertRaises(AccessDenied):
            self.guard.check_login_allowed(self.tenant_user)
        self.assertTrue(self.guard.check_login_allowed(self.provider_user))

    # -- expired beyond grace ---------------------------------------------
    def test_expired_beyond_grace_blocks(self):
        self._set_tenant(state="active", days=-10, grace=7)
        self.assertEqual(self.guard._status()["mode"], "blocked_expired")
        with self.assertRaises(AccessDenied) as ctx:
            self.guard.check_login_allowed(self.tenant_user)
        self.assertIn("انتهى اشتراكك", str(ctx.exception))
        self.assertTrue(self.guard.check_login_allowed(self.provider_user))

    def test_expired_login_via_authenticate(self):
        """End-to-end: res.users.authenticate itself must refuse."""
        self._set_tenant(state="active", days=-10, grace=7)
        with self.assertRaises(AccessDenied):
            self.env["res.users"].authenticate(
                {"type": "password", "login": "tenant1",
                 "password": "Tenant123!"}, {})
        info = self.env["res.users"].authenticate(
            {"type": "password", "login": "esy-admin",
             "password": "Provider123!"}, {})
        self.assertEqual(info["uid"], self.provider_user.id)

    # -- grace: read-only ---------------------------------------------------
    def test_grace_login_allowed_but_readonly(self):
        self._set_tenant(state="active", days=-3, grace=7)
        self.assertEqual(self.guard._status()["mode"], "grace")
        self.assertTrue(self.guard.check_login_allowed(self.tenant_user))
        self.assertTrue(self.guard.is_readonly_for(self.tenant_user))
        self.assertFalse(self.guard.is_readonly_for(self.provider_user))
        # Probe model: res.partner.category — lightweight, and avoids
        # cross-addon record rules (e.g. HR's) that are not yet loaded
        # in scoped ``-u`` test runs.
        with self.assertRaises(UserError):
            self.env["res.partner.category"].with_user(
                self.tenant_user).create({"name": "Nope"})
        existing = self.env["res.partner.category"].sudo().create({"name": "Seed"})
        with self.assertRaises(UserError):
            existing.with_user(self.tenant_user).write({"name": "Changed"})
        with self.assertRaises(UserError):
            existing.with_user(self.tenant_user).unlink()
        # Reads still work, provider + superuser writes still work.
        self.assertTrue(existing.with_user(self.tenant_user).name)
        existing.with_user(self.provider_user).write({"name": "Provider OK"})
        self.assertEqual(existing.name, "Provider OK")
        existing.sudo().write({"name": "Sudo OK"})

    # -- user limit ---------------------------------------------------------
    def test_user_limit(self):
        users = self.env["res.users"].sudo()
        current = users.search_count([
            ("share", "=", False), ("active", "=", True),
            ("login", "!=", "esy-admin")])
        self._set_tenant(state="active", days=30, max_users=current)
        with self.assertRaises(UserError):
            users.create({"name": "One Too Many", "login": "toomany"})
        # Portal users do not count.
        portal = users.create({
            "name": "Portal", "login": "portal1",
            "group_ids": [(6, 0, [self.env.ref("base.group_portal").id])],
        })
        self.assertTrue(portal.id)
        # Raising the limit lets creation through again.
        self.ICP.set_param("esy_saas.max_users", str(current + 1))
        extra = users.create({"name": "Extra", "login": "extra1"})
        self.assertTrue(extra.id)

    # -- warnings -----------------------------------------------------------
    def test_warning_ladder_and_dedup(self):
        self._set_tenant(state="active", days=5)
        before = self.env["mail.message"].sudo().search_count(
            [("model", "=", "res.partner"),
             ("res_id", "=", self.admin_partner.id)])
        self.guard._cron_daily()
        after = self.env["mail.message"].sudo().search_count(
            [("model", "=", "res.partner"),
             ("res_id", "=", self.admin_partner.id)])
        self.assertEqual(after, before + 1)
        self.assertEqual(self.ICP.get_param("esy_saas.warn_stage"), "d7")
        self.assertEqual(self.ICP.get_param("esy_saas.days_left"), "5")
        # Second run: same stage -> no duplicate warning.
        self.guard._cron_daily()
        final = self.env["mail.message"].sudo().search_count(
            [("model", "=", "res.partner"),
             ("res_id", "=", self.admin_partner.id)])
        self.assertEqual(final, after)
