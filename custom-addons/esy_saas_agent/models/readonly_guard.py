# -*- coding: utf-8 -*-
"""Read-only grace enforcement.

When a tenant is inside the grace window (expired, within
``esy_saas.grace_days``), tenant users may look, print and export but
must not change data. The least invasive mechanism that covers EVERY
model — present and future, ours and core's — is a guard on
``BaseModel.create/write/unlink`` installed by this addon at import
time (no core file is touched; the guard is inert whenever the
database is not a SaaS tenant, and it never applies to superuser
operations, so installs/upgrades/cron keep working).

Whitelisted models stay writable because the system itself needs them
to function during grace (login bookkeeping, chatter, notifications,
bus presence, the guard's own parameters).
"""
import logging

from odoo import _, api, models
from odoo.exceptions import UserError

_logger = logging.getLogger(__name__)

_WHITELIST = frozenset({
    "res.users.log",        # written by _update_last_login at login
    "ir.config_parameter",  # the guard's own state
    "mail.message",         # chatter (warnings, notes)
    "mail.notification",
    "mail.mail",            # outgoing warning mail
    "mail.followers",
    "bus.presence",         # longpolling presence pings
    "ir.sessions",
})


def _check_readonly(records):
    env = records.env
    if env.su or not env.user or records._name in _WHITELIST:
        return
    if "esy.saas.guard" not in env.registry.models:
        # Multi-database processes (the SaaS norm): this module's code
        # is imported process-wide as soon as ANY served database has
        # the agent installed, but the guard model exists only in
        # tenant registries. Other databases served by the same
        # process — above all the control DB — must stay unaffected.
        # (Found by the Stage-4 live proof: manager action_sync on the
        # control DB crashed with KeyError 'esy.saas.guard'.)
        return
    guard = env["esy.saas.guard"]
    if guard.is_readonly_for(env.user):
        raise UserError(_(
            "النظام في وضع الاطّلاع فقط (فترة سماح بعد انتهاء "
            "الاشتراك). لا يمكن الإدخال أو التعديل حتى تجديد الاشتراك."
        ))


_orig_create = models.BaseModel.create
_orig_write = models.BaseModel.write
_orig_unlink = models.BaseModel.unlink


@api.model_create_multi
def _guarded_create(self, vals_list):
    # The decorator is load-bearing, not cosmetic: RPC dispatch
    # (odoo.service.model.call_kw) decides from the ``_api_model``
    # marker that model_create_multi sets whether the client's single
    # vals dict is wrapped into a list. Without it, dispatch consumed
    # the dict as record ids and called create() with no argument —
    # every external-API create on a model without its own create
    # override (most transient wizards, e.g. account.payment.register
    # and sale.advance.payment.inv) crashed with
    # "TypeError: _guarded_create() missing 1 required positional
    # argument: 'vals_list'". Found by the 2026-11-30 system test
    # battery (multi-user XML-RPC section); internal ORM calls and the
    # web UI were never affected, which is why it shipped unnoticed.
    _check_readonly(self)
    return _orig_create(self, vals_list)


def _guarded_write(self, vals):
    _check_readonly(self)
    return _orig_write(self, vals)


def _guarded_unlink(self):
    _check_readonly(self)
    return _orig_unlink(self)


if not getattr(models.BaseModel, "_esy_saas_guarded", False):
    models.BaseModel.create = _guarded_create
    models.BaseModel.write = _guarded_write
    models.BaseModel.unlink = _guarded_unlink
    models.BaseModel._esy_saas_guarded = True
    _logger.info("esy_saas_agent: read-only grace guard installed")
