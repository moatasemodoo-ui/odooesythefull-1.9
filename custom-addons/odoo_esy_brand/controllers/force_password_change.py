# SPDX-License-Identifier: LGPL-3.0-or-later
from odoo import _, http
from odoo.exceptions import AccessDenied, UserError
from odoo.http import request

from ..models.ir_http import FORCE_PASSWORD_CHANGE_PATH


class EsyForcePasswordChange(http.Controller):
    """Mandatory password change at first login (19.0.6.1.0).

    Reached only through the ir.http dispatch gate
    (models/ir_http.py): a logged-in user whose
    ``esy_force_password_change`` flag is set is redirected here
    before any backend endpoint runs. The user stays logged in —
    this screen is a gate, not a logout — and the gate keeps
    bouncing every app URL back here until the flag clears.

    On a successful change the flag is cleared in the same request
    and the session token is refreshed (core's own pattern after a
    password change, see web's switch_to_admin and auth_totp), so
    the user walks straight into the system without re-logging in.
    """

    @http.route("/odoo_esy/logout", type="http", auth="user")
    def esy_logout(self):
        # A gated user must never be trapped: the change screen
        # links here, and the dispatch gate exempts this path.
        request.session.logout()
        return request.redirect("/web/login")

    # website=True is required when the website module is installed: the
    # change form renders inside web.login_layout, which the website
    # module swaps for its own layout needing the website request
    # context (the same reason core's website module re-declares
    # /web/login with website=True). The flag is inert metadata when
    # website is not installed.
    @http.route(
        FORCE_PASSWORD_CHANGE_PATH,
        type="http",
        auth="user",
        methods=["GET", "POST"],
        csrf=True,
        website=True,
    )
    def force_password_change(self, **post):
        user = request.env.user
        if not user.esy_force_password_change:
            return request.redirect("/odoo")
        values = {"error": None}
        if request.httprequest.method == "POST":
            new_password = post.get("new_password") or ""
            confirm_password = post.get("confirm_password") or ""
            error = self._validate(user, new_password, confirm_password)
            if error is None:
                try:
                    user._change_password(new_password)
                except UserError as exc:
                    error = str(exc)
            if error is None:
                user.sudo().write({"esy_force_password_change": False})
                # The session token is derived from the password
                # hash: refresh it (after clearing the ormcache that
                # memoizes it per session id), or the very next
                # request would find this session expired.
                request.env.registry.clear_cache()
                request.session.session_token = user._compute_session_token(
                    request.session.sid
                )
                return request.redirect("/odoo")
            values["error"] = error
        return request.render(
            "odoo_esy_brand.force_password_change", values
        )

    def _validate(self, user, new_password, confirm_password):
        if not new_password:
            return _("Please enter a new password.")
        if new_password != confirm_password:
            return _(
                "The new password and its confirmation must be identical."
            )
        if len(new_password) < user.ESY_PASSWORD_MIN_LENGTH:
            return _("The password must be more than 8 characters long.")
        # Reject keeping the same password: if the candidate
        # authenticates against the CURRENT hash, it IS the current
        # password. _check_credentials is core's own verifier.
        try:
            user._check_credentials(
                {"type": "password", "password": new_password},
                {"interactive": True},
            )
        except AccessDenied:
            return None
        return _(
            "The new password must be different from the current password."
        )
