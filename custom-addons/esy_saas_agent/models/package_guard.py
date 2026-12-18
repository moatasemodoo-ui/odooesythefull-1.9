# -*- coding: utf-8 -*-
"""Package guard: close the tenant-admin escalation hole.

Two levels, enforced server-side (never by hiding buttons):

* System owner (``base.group_system``): installs modules, assigns the
  package, grants any group. This account is never handed to a client.
* Company manager (``esy_saas_agent.group_company_manager``) and every
  other non-system user: manages users inside their own package only.

Rules for any non-system actor (superuser operations always pass, so
installs/upgrades/cron/provisioning keep working):

1. Module install / upgrade / uninstall is refused
   (``ir.module.module`` buttons and ``state`` writes).
2. A user may only be granted groups the actor already holds
   (implied closure included) — nobody grants beyond their package,
   and ``base.group_system`` can therefore never be self-granted.
3. Non-system actors cannot modify a system-owner account at all.
4. ``res.groups``, ``ir.model.access`` and ``ir.rule`` are read-only
   for non-system actors (closes the ``base.group_erp_manager``
   "Access Rights" path, which core grants full write on those
   models and on ``res.users``).

Unlike the subscription ladder, this guard is NOT conditional on
``esy_saas.state``: the package boundary must hold in every database
where a company manager exists, tenant or trial.
"""
import logging

from odoo import _, api, models
from odoo.exceptions import AccessError

_logger = logging.getLogger(__name__)

MSG_MODULE = _(
    "تثبيت التطبيقات أو ترقيتها أو إزالتها من صلاحية صاحب النظام "
    "فقط. باقتك الحالية لا تشمل هذا الإجراء، تواصل مع مزوّد الخدمة."
)
MSG_GROUP_GRANT = _(
    "لا يمكنك منح صلاحية لا تملكها أنت. منح المجموعات خارج باقتك "
    "من صلاحية صاحب النظام فقط."
)
MSG_SYSTEM_USER = _(
    "لا يمكنك تعديل حساب صاحب النظام."
)
MSG_SECURITY_MODEL = _(
    "تعديل المجموعات وقواعد الصلاحيات من صلاحية صاحب النظام فقط."
)


def _is_system_actor(env):
    if env.su:
        return True
    user = env.user
    if not user:
        return False
    return user.has_group("base.group_system")


def _resulting_group_ids(current_ids, commands):
    """Apply m2m commands to a set of group ids, return the result."""
    result = set(current_ids)
    for command in commands or []:
        if not isinstance(command, (list, tuple)) or not command:
            continue
        op = command[0]
        if op == 6:
            result = set(command[2] or [])
        elif op == 4:
            result.add(command[1])
        elif op in (2, 3):
            result.discard(command[1])
        elif op == 5:
            result = set()
    return result


class IrModuleModule(models.Model):
    _inherit = "ir.module.module"

    def _esy_check_module_admin(self):
        if not _is_system_actor(self.env):
            raise AccessError(MSG_MODULE)

    def button_immediate_install(self):
        self._esy_check_module_admin()
        return super().button_immediate_install()

    def button_immediate_install_app(self):
        self._esy_check_module_admin()
        return super().button_immediate_install_app()

    def button_immediate_upgrade(self):
        self._esy_check_module_admin()
        return super().button_immediate_upgrade()

    def button_immediate_uninstall(self):
        self._esy_check_module_admin()
        return super().button_immediate_uninstall()

    def button_install(self):
        self._esy_check_module_admin()
        return super().button_install()

    def button_upgrade(self):
        self._esy_check_module_admin()
        return super().button_upgrade()

    def button_uninstall(self):
        self._esy_check_module_admin()
        return super().button_uninstall()

    def write(self, vals):
        if "state" in vals:
            self._esy_check_module_admin()
        return super().write(vals)


class ResUsersPackageGuard(models.Model):
    _inherit = "res.users"

    def _esy_check_group_grant(self, current_ids, vals):
        """Refuse granting groups the actor does not hold."""
        commands = None
        for key in ("group_ids", "groups_id"):
            if key in vals:
                commands = vals[key]
                break
        if commands is None:
            return
        resulting = _resulting_group_ids(current_ids, commands)
        added = resulting - set(current_ids)
        if not added:
            return
        actor_groups = set(self.env.user.all_group_ids.ids)
        if not added.issubset(actor_groups):
            raise AccessError(MSG_GROUP_GRANT)

    @api.model_create_multi
    def create(self, vals_list):
        if not _is_system_actor(self.env):
            for vals in vals_list:
                self._esy_check_group_grant([], vals)
        return super().create(vals_list)

    def write(self, vals):
        if not _is_system_actor(self.env):
            system_group = self.env.ref("base.group_system")
            for user in self:
                if system_group in user.all_group_ids:
                    raise AccessError(MSG_SYSTEM_USER)
                self._esy_check_group_grant(user.group_ids.ids, vals)
        return super().write(vals)


class _SecurityModelGuard(models.AbstractModel):
    """Read-only security models for non-system actors."""

    _name = "esy.saas.security.guard"
    _description = "Package guard for security models"

    def _esy_check(self):
        if not _is_system_actor(self.env):
            raise AccessError(MSG_SECURITY_MODEL)


class ResGroups(models.Model):
    _inherit = ["res.groups", "esy.saas.security.guard"]

    @api.model_create_multi
    def create(self, vals_list):
        self._esy_check()
        return super().create(vals_list)

    def write(self, vals):
        self._esy_check()
        return super().write(vals)

    def unlink(self):
        self._esy_check()
        return super().unlink()


class IrModelAccess(models.Model):
    _inherit = ["ir.model.access", "esy.saas.security.guard"]

    @api.model_create_multi
    def create(self, vals_list):
        self._esy_check()
        return super().create(vals_list)

    def write(self, vals):
        self._esy_check()
        return super().write(vals)

    def unlink(self):
        self._esy_check()
        return super().unlink()


class IrRule(models.Model):
    _inherit = ["ir.rule", "esy.saas.security.guard"]

    @api.model_create_multi
    def create(self, vals_list):
        self._esy_check()
        return super().create(vals_list)

    def write(self, vals):
        self._esy_check()
        return super().write(vals)

    def unlink(self):
        self._esy_check()
        return super().unlink()
