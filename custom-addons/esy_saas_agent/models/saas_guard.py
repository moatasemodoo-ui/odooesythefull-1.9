# -*- coding: utf-8 -*-
"""Subscription guard for one tenant database.

All state lives in ``ir.config_parameter`` so the provider console
(esy_saas_manager, in the control database) can drive this tenant over
XML-RPC without any extra schema. Nothing here runs when the parameters
are absent: a database without ``esy_saas.state`` is a local install
and stays fully open.
"""
import logging

from odoo import _, api, fields, models
from odoo.exceptions import AccessDenied

_logger = logging.getLogger(__name__)

MSG_SUSPENDED = _(
    "هذا الحساب موقوف مؤقتًا من مزوّد الخدمة. "
    "للاستفسار أو إعادة التفعيل تواصل مع المزوّد."
)
MSG_EXPIRED = _(
    "انتهى اشتراكك في نظام OdooESY. بياناتك محفوظة ولم تُحذف. "
    "جدّد اشتراكك لاستعادة الوصول: تواصل مع المزوّد."
)
MSG_READONLY = _(
    "اشتراكك منتهٍ وأنت الآن في فترة السماح (للاطّلاع فقط). "
    "جدّد اشتراكك لاستعادة إمكانية الإدخال والتعديل."
)

# Warning stages, from least to most urgent.
_STAGES = ("d7", "d3", "d1", "grace")


class EsySaasGuard(models.AbstractModel):
    _name = "esy.saas.guard"
    _description = "OdooESY SaaS tenant guard"

    # ------------------------------------------------------------------
    # Parameters
    # ------------------------------------------------------------------
    @api.model
    def _params(self):
        """Return the subscription dict, or None when not a SaaS tenant."""
        ICP = self.env["ir.config_parameter"].sudo()
        state = ICP.get_param("esy_saas.state")
        if not state:
            return None
        expiry = None
        raw_expiry = ICP.get_param("esy_saas.expiry_date")
        if raw_expiry:
            try:
                expiry = fields.Date.from_string(raw_expiry)
            except (ValueError, TypeError):
                _logger.warning(
                    "esy_saas_agent: unparsable expiry_date %r — treating "
                    "the tenant as having no expiry", raw_expiry,
                )
        try:
            grace_days = int(ICP.get_param("esy_saas.grace_days", "7") or 7)
        except (TypeError, ValueError):
            grace_days = 7
        try:
            max_users = int(ICP.get_param("esy_saas.max_users", "0") or 0)
        except (TypeError, ValueError):
            max_users = 0
        return {
            "state": state,
            "plan": ICP.get_param("esy_saas.plan", ""),
            "expiry": expiry,
            "grace_days": max(0, grace_days),
            "max_users": max(0, max_users),
            "provider_login": ICP.get_param(
                "esy_saas.provider_login", "esy-admin") or "esy-admin",
            "tenant_admin_login": ICP.get_param(
                "esy_saas.tenant_admin_login", "admin") or "admin",
        }

    # ------------------------------------------------------------------
    # Ladder
    # ------------------------------------------------------------------
    @api.model
    def _status(self):
        """Current ladder position.

        Returns a dict with ``mode`` in:
        ``open`` (not a tenant / no expiry), ``ok`` (healthy, with
        ``days_left``), ``grace`` (expired but inside the read-only
        grace window, with ``days_over``), ``blocked_suspended`` or
        ``blocked_expired``.
        """
        params = self._params()
        if not params:
            return {"mode": "open", "params": None}
        if params["state"] == "suspended":
            return {"mode": "blocked_suspended", "params": params}
        if not params["expiry"]:
            return {"mode": "ok", "days_left": None, "params": params}
        today = fields.Date.context_today(self)
        days_left = (params["expiry"] - today).days
        if days_left >= 0:
            return {"mode": "ok", "days_left": days_left, "params": params}
        days_over = -days_left
        if days_over <= params["grace_days"]:
            return {
                "mode": "grace", "days_over": days_over, "params": params,
            }
        return {"mode": "blocked_expired", "params": params}

    @api.model
    def check_login_allowed(self, user):
        """Raise AccessDenied (Arabic, login-page visible) when the
        ladder forbids this user from entering. Provider always passes.
        """
        params = self._params()
        if not params or user.login == params["provider_login"]:
            return True
        status = self._status()
        if status["mode"] == "blocked_suspended":
            raise AccessDenied(MSG_SUSPENDED)
        if status["mode"] == "blocked_expired":
            raise AccessDenied(MSG_EXPIRED)
        # Healthy-but-close or grace: make sure the warning went out.
        if status["mode"] == "grace" or (
            status["mode"] == "ok"
            and status.get("days_left") is not None
            and status["days_left"] <= 7
        ):
            self._maybe_warn(status)
        return True

    @api.model
    def is_readonly_for(self, user):
        """True when this user is inside the read-only grace window."""
        params = self._params()
        if not params or user.login == params["provider_login"]:
            return False
        return self._status()["mode"] == "grace"

    # ------------------------------------------------------------------
    # User limit
    # ------------------------------------------------------------------
    @api.model
    def check_user_slot(self, extra_active_internal=0):
        """Refuse (UserError, Arabic) when activating one more internal
        user would pass the plan limit. No-op when unlimited/local."""
        from odoo.exceptions import UserError

        params = self._params()
        if not params or not params["max_users"]:
            return True
        count = self.env["res.users"].sudo().search_count([
            ("share", "=", False),
            ("active", "=", True),
            ("login", "!=", params["provider_login"]),
        ])
        if count + extra_active_internal > params["max_users"]:
            raise UserError(_(
                "وصلت إلى الحد الأقصى لعدد المستخدمين في باقتك "
                "(%(limit)s مستخدمين). راسل المزوّد لترقية الباقة "
                "أو إضافة مستخدمين."
            ) % {"limit": params["max_users"]})
        return True

    # ------------------------------------------------------------------
    # Warnings (mail + chatter to the tenant admin)
    # ------------------------------------------------------------------
    @api.model
    def _current_stage(self, status):
        if status["mode"] == "grace":
            return "grace"
        days_left = status.get("days_left")
        if days_left is None or days_left > 7:
            return None
        if days_left <= 1:
            return "d1"
        if days_left <= 3:
            return "d3"
        return "d7"

    @api.model
    def _maybe_warn(self, status):
        """Send the warning for the current stage once (per stage).

        Never raises: a warning problem must not break a login or a
        cron run — it is logged instead.
        """
        try:
            self._maybe_warn_inner(status)
        except Exception:  # noqa: BLE001 — deliberate guard rail
            _logger.exception("esy_saas_agent: warning dispatch failed")

    @api.model
    def _maybe_warn_inner(self, status):
        ICP = self.env["ir.config_parameter"].sudo()
        stage = self._current_stage(status)
        sent = ICP.get_param("esy_saas.warn_stage", "") or ""
        if stage is None:
            if sent:
                ICP.set_param("esy_saas.warn_stage", "")
            return
        if sent and _STAGES.index(sent) >= _STAGES.index(stage):
            return  # this stage (or a more urgent one) already warned
        params = status["params"]
        admin = self.env["res.users"].sudo().search(
            [("login", "=", params["tenant_admin_login"])], limit=1)
        if not admin:
            admin = self.env["res.users"].sudo().search(
                [("groups_id", "in", self.env.ref("base.group_system").id)],
                limit=1)
        if not admin:
            return
        expiry_txt = params["expiry"].strftime("%Y-%m-%d") if (
            params and params["expiry"]) else ""
        if stage == "grace":
            subject = _(
                "اشتراك OdooESY منتهٍ — بدأت فترة السماح (اطّلاع فقط)")
            body = _(
                "انتهى اشتراككم بتاريخ %(date)s ودخل النظام فترة سماح "
                "مدتها %(grace)s أيام: يمكنكم الاطّلاع والطباعة "
                "والتصدير فقط، دون إدخال أو تعديل. جدّدوا الاشتراك قبل "
                "انتهاء فترة السماح حتى لا يتوقف الدخول."
            ) % {"date": expiry_txt, "grace": params["grace_days"]}
        else:
            days = status.get("days_left")
            subject = _(
                "تنبيه: اشتراك OdooESY ينتهي بعد %(days)s يوم"
            ) % {"days": days}
            body = _(
                "ينتهي اشتراككم في نظام OdooESY بتاريخ %(date)s "
                "(المتبقي %(days)s يوم). بعد الانتهاء تدخلون فترة سماح "
                "للاطّلاع فقط ثم يتوقف الدخول. بياناتكم محفوظة دائمًا. "
                "للتجديد تواصلوا مع المزوّد."
            ) % {"date": expiry_txt, "days": days}
        partner = admin.partner_id
        partner.sudo().message_post(
            subject=subject, body=body, message_type="notification",
            subtype_xmlid="mail.mt_note",
        )
        if partner.email:
            self.env["mail.mail"].sudo().create({
                "subject": subject,
                "body_html": "<p>%s</p>" % body,
                "email_to": partner.email,
                "auto_delete": True,
            }).send()
        ICP.set_param("esy_saas.warn_stage", stage)

    # ------------------------------------------------------------------
    # Daily cron
    # ------------------------------------------------------------------
    @api.model
    def _cron_daily(self):
        """Refresh days-left and drive the warning ladder once a day."""
        params = self._params()
        if not params:
            return
        ICP = self.env["ir.config_parameter"].sudo()
        status = self._status()
        if params["expiry"]:
            today = fields.Date.context_today(self)
            ICP.set_param(
                "esy_saas.days_left",
                str((params["expiry"] - today).days),
            )
        if status["mode"] in ("ok", "grace"):
            self._maybe_warn(status)
        # Keep the tenant admin's own record tidy: after renewal the
        # ladder resets itself because _current_stage returns None and
        # _maybe_warn clears warn_stage.
        _logger.info(
            "esy_saas_agent daily check: state=%s mode=%s expiry=%s",
            params["state"], status["mode"], params["expiry"],
        )
