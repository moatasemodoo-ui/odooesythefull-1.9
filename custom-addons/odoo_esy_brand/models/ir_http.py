# SPDX-License-Identifier: LGPL-3.0-or-later
import logging

from odoo import models
from odoo.http import request

from .res_config_settings import PORTAL_URL_DEFAULT, PORTAL_URL_PARAMETER

_logger = logging.getLogger(__name__)

# Forced first-login password change (owner order 2026-11-30, brand
# 19.0.6.1.0). The change screen lives in
# controllers/force_password_change.py at this path.
FORCE_PASSWORD_CHANGE_PATH = "/odoo_esy/force_password_change"


class IrHttp(models.AbstractModel):
    _inherit = "ir.http"

    @classmethod
    def _dispatch(cls, endpoint):
        # Gate: a user whose account carries
        # esy_force_password_change (set for admin-created accounts
        # and admin password resets — see models/res_users.py) is
        # bounced to the mandatory change screen before ANY backend
        # endpoint runs, and keeps being bounced until the password
        # is changed. The session itself is left fully logged in —
        # this is a redirect, not a logout.
        #
        # What counts as "the backend": every route with auth='user'
        # (all webclient RPC/action routes, portal, load_menus, ...)
        # PLUS the webclient entry routes '/web', '/odoo',
        # '/odoo/<path>' and '/scoped_app/<path>', which are
        # auth='none' by core design (they check the session
        # internally) and are therefore matched by path. Public
        # website/portal pages (auth='public') are NOT gated: they
        # are public content, and the moment the user heads for an
        # app or their account the gate applies.
        #
        # Never gated: the change screen itself, the logout route,
        # and every auth='none'/'public' route the login and change
        # pages need (assets, static files). Two deliberate
        # exemptions inside the auth='user' set: /odoo_esy/logout (a
        # gated user must never be trapped) and
        # /web/session/get_session_info — it returns session
        # METADATA only (no business data; the webclient cannot boot
        # anyway because /odoo itself is gated), and it is the
        # contract other clients use to learn session state. API and
        # XML-RPC entry points authenticate per call (auth='none',
        # no web session), so provider tooling (the SaaS
        # manager/agent acting as the unflagged provider account)
        # is untouched by this gate.
        try:
            if request.session.uid and request.db:
                path = request.httprequest.path
                routing = endpoint.routing or {}
                gated = (
                    routing.get("auth") == "user"
                    or path == "/web"
                    or path == "/odoo"
                    or path.startswith("/odoo/")
                    or path.startswith("/scoped_app/")
                )
                if (
                    gated
                    and path != FORCE_PASSWORD_CHANGE_PATH
                    and path != "/odoo_esy/logout"
                    and path != "/web/session/get_session_info"
                    and not path.startswith("/web/session/logout")
                ):
                    user = (
                        request.env["res.users"]
                        .sudo()
                        .browse(request.session.uid)
                    )
                    if user.exists() and user.esy_force_password_change:
                        return cls._redirect(FORCE_PASSWORD_CHANGE_PATH)
        except Exception:
            # Fail open, loudly: a broken gate must never lock every
            # user out of the system; the error is logged for review.
            _logger.exception("Odoo.Esy forced-password-change gate failed")
        return super()._dispatch(endpoint)

    def session_info(self):
        info = super().session_info()
        if self.env.user._is_internal():
            # White label (owner order 2026-11-30): the «My Package»
            # («باقتي») user-menu item reads its target from here.
            # The value lives in ir.config_parameter, which normal
            # users may not read directly — session_info is the safe
            # channel. Falls back to the default (the launcher home)
            # when the parameter is missing or blank.
            # Tenant databases (esy_saas.state present): «باقتي» must
            # land on the agent's subscription page, never the
            # launcher home — checked here because this session_info
            # runs after esy_saas_agent's and would overwrite it.
            if self.env["ir.config_parameter"].sudo().get_param(
                    "esy_saas.state"):
                info["odoo_esy_portal_url"] = "/my/package"
            else:
                info["odoo_esy_portal_url"] = (
                    self.env["ir.config_parameter"]
                    .sudo()
                    .get_param(PORTAL_URL_PARAMETER)
                    or PORTAL_URL_DEFAULT
                )
            # The brand JS reads this once at boot and paints
            # body[data-esy-*] before the first screen renders, so the
            # user's saved launcher sizes need no extra RPC and are
            # already correct on the very first paint after login.
            info["odoo_esy_brand"] = self.env.user._esy_appearance()
            # Owner decision 2026-11-28: after login, every user
            # lands on the index page — the mohammed_home_launcher
            # grid.  session_info's home_action_id is the web
            # client's fallback action: it is used ONLY when the
            # requested URL carries no action of its own (the plain
            # post-login landing), so deep links to a specific
            # action/record still land on their target untouched
            # (web/static/src/webclient/actions/action_service.js:
            # homeActionId is consulted only when no actionRequest
            # was found).  The launcher action is referenced by its
            # XMLID — never a numeric id, which differs per database.
            # The user's stored Home Action preference is not
            # rewritten; this only sets the effective landing action.
            launcher_action = self.env.ref(
                "mohammed_home_launcher.action_mohammed_home_launcher",
                raise_if_not_found=False,
            )
            if launcher_action:
                info["home_action_id"] = launcher_action.id
        return info
