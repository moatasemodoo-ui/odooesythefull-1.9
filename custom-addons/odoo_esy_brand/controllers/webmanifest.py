# SPDX-License-Identifier: LGPL-3.0-or-later
"""White label (owner order 2026-11-30, brand 19.0.5.10.0): the PWA
manifest must carry the Odoo.ESY identity, not Odoo's.

The manifest NAME needs no code: web's WebManifest controller reads
it from the ir.config_parameter web.web_app_name, which this module
sets to "Odoo.ESY" (models/whitelabel.py). The ICONS, however, are
hard-coded in core to /web/static/img/odoo-icon-*.png, so this
subclass swaps them for the brand's own icon after core has built
the manifest. Everything else (scope, start_url, colours, shortcuts)
is core's, untouched.
"""

from odoo.addons.web.controllers.webmanifest import WebManifest

BRAND_ICON = "/odoo_esy_brand/static/description/icon.png"


class EsyWebManifest(WebManifest):

    def _get_webmanifest(self):
        manifest = super()._get_webmanifest()
        manifest["icons"] = [
            {"src": BRAND_ICON, "sizes": size, "type": "image/png"}
            for size in ("192x192", "512x512")
        ]
        return manifest
