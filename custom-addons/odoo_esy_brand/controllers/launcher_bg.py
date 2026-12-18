# SPDX-License-Identifier: LGPL-3.0-or-later
import base64

from odoo import http
from odoo.http import request


class EsyLauncherBackground(http.Controller):
    """Serves the CURRENT user's own uploaded launcher background.

    The image lives in a Binary field on res.users (Phase B of the
    UI-spec adoption). It is deliberately not part of session_info;
    this route is authenticated, takes no record id, and can only
    ever return the requester's own image — one user can never fetch
    another user's background through it.
    """

    @http.route("/odoo_esy_brand/launcher_bg", type="http", auth="user")
    def launcher_bg(self):
        image = request.env.user.esy_launcher_bg_image
        if not image:
            return request.not_found()
        data = base64.b64decode(image)
        return request.make_response(
            data,
            headers=[
                ("Content-Type", "image/png"),
                ("Cache-Control", "private, max-age=3600"),
            ],
        )
