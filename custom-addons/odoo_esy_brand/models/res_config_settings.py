# SPDX-License-Identifier: LGPL-3.0-or-later
from odoo import fields, models

# White label (owner order 2026-11-30): the «My Package» («باقتي»)
# user-menu item opens this address. It is a plain config parameter
# so the owner retargets the item from Settings -> Odoo.Esy with no
# code change: an internal path (the default "/odoo" — the launcher
# home this system lands on) navigates in the same tab, while a full
# http(s) URL (the final portal address, activated later by the
# owner) opens in a new tab. The client receives the value through
# session_info (models/ir_http.py); normal users never read
# ir.config_parameter directly.
PORTAL_URL_PARAMETER = "odoo_esy_brand.portal_url"
PORTAL_URL_DEFAULT = "/odoo"


class ResConfigSettings(models.TransientModel):
    _inherit = "res.config.settings"

    esy_portal_url = fields.Char(
        string="Our Website URL (My Package Button)",
        config_parameter=PORTAL_URL_PARAMETER,
        default=PORTAL_URL_DEFAULT,
        help="Address opened by the «My Package» item in the user menu. "
             "Keep an internal path (for example /odoo) to stay inside "
             "the system, or paste your full website address "
             "(https://...) to open it in a new tab.",
    )
