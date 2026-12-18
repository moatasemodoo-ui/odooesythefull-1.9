# -*- coding: utf-8 -*-
"""Login enforcement + per-plan user limit.

The check runs in ``_login`` AFTER core has verified the credentials:
an attacker without a valid password learns nothing about the tenant's
subscription state (no oracle), while a legitimate user with valid
credentials gets the friendly Arabic AccessDenied message — which the
web login form renders verbatim (web/controllers/home.py).
"""
from odoo import api, models


class ResUsers(models.Model):
    _inherit = "res.users"

    def _login(self, credential, user_agent_env):
        auth_info = super()._login(credential, user_agent_env)
        user = self.browse(auth_info["uid"])
        self.env["esy.saas.guard"].check_login_allowed(user)
        return auth_info

    # ------------------------------------------------------------------
    # Plan user limit: refuse creating/activating internal users beyond
    # esy_saas.max_users. Portal/public users never count.
    # ------------------------------------------------------------------
    def _esy_vals_is_internal(self, vals):
        """Heuristic for create(): a new user is internal unless the
        caller explicitly made it portal/public (by groups or share)."""
        if vals.get("share"):
            return False
        group_ids = []
        for key in ("group_ids", "groups_id"):
            for command in vals.get(key) or []:
                if isinstance(command, (list, tuple)):
                    if command[0] == 6:
                        group_ids = list(command[2])
                    elif command[0] == 4:
                        group_ids.append(command[1])
        if group_ids:
            portal = self.env.ref("base.group_portal").id
            public = self.env.ref("base.group_public").id
            if all(gid in (portal, public) for gid in group_ids):
                return False
        return True

    @api.model_create_multi
    def create(self, vals_list):
        guard = self.env["esy.saas.guard"]
        extra = sum(
            1 for vals in vals_list
            if vals.get("active", True) and self._esy_vals_is_internal(vals)
        )
        if extra:
            guard.check_user_slot(extra)
        return super().create(vals_list)

    def write(self, vals):
        if vals.get("active"):
            guard = self.env["esy.saas.guard"]
            activating = self.filtered(
                lambda u: not u.active and not u.share)
            if activating:
                guard.check_user_slot(len(activating))
        return super().write(vals)
