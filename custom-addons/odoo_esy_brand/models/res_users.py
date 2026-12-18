# SPDX-License-Identifier: LGPL-3.0-or-later
from odoo import _, api, fields, models
from odoo.exceptions import UserError

# Odoo.Esy Design System — per-user appearance preferences (owner spec
# 2026-11-28, sections 4 and 11). These five fields are the ONLY model
# change in the whole design-system round: they store how THIS user
# wants the app launcher sized. They carry no business data, change no
# permission and no workflow; the brand JS reads them once at boot via
# ir.http session_info and paints body[data-esy-*] attributes, and the
# design-system CSS keys every size off those attributes.
#
# Medium is the default everywhere, exactly as the spec requires.
ESY_ICON_SIZES = [
    ("small", "Small"),
    ("medium", "Medium"),
    ("large", "Large"),
]
ESY_TILE_SIZES = [
    ("small", "Small"),
    ("medium", "Medium"),
    ("large", "Large"),
]
ESY_NAME_SIZES = [
    ("small", "Small"),
    ("medium", "Medium"),
    ("large", "Large"),
]
ESY_SPACINGS = [
    ("compact", "Compact"),
    ("comfortable", "Comfortable"),
    ("wide", "Wide"),
]

ESY_LAUNCHER_BG_MODES = [
    ("gradient", "Mauve gradient (spec default)"),
    ("color", "Custom colour"),
    ("image", "Custom image"),
    ("hidden", "Hidden (plain page background)"),
]

# UI-spec adoption (19.0.6.0.0, plan Phase B): the three-step sizes
# are kept for compatibility, and the spec's continuous controls are
# added alongside them — a 48-96px icon TILE slider (D4: the number
# is the tile box, the glyph scales inside it), launcher background
# settings (mode / colour / uploaded image) and icon-card settings
# (show / colour / opacity). Migration of saved values: the slider
# defaults to 78 (the old Medium tile); _esy_appearance() derives it
# from the legacy three-step field whenever it was never touched, so
# no user loses their saved sizing.
ESY_ICON_PX_BY_STEP = {"small": 60, "medium": 78, "large": 96}

ESY_APPEARANCE_FIELDS = [
    "esy_icon_size",
    "esy_tile_size",
    "esy_name_size",
    "esy_spacing",
    "esy_launcher_columns",
    "esy_icon_px",
    "esy_launcher_bg_mode",
    "esy_launcher_bg_color",
    "esy_launcher_bg_image",
    "esy_tile_show",
    "esy_tile_color",
    "esy_tile_opacity",
]

ESY_APPEARANCE_DEFAULTS = {
    "esy_icon_size": "medium",
    "esy_tile_size": "medium",
    "esy_name_size": "medium",
    "esy_spacing": "comfortable",
    "esy_launcher_columns": 0,
    "esy_icon_px": 78,
    "esy_launcher_bg_mode": "gradient",
    "esy_launcher_bg_color": "#714B67",
    "esy_tile_show": True,
    "esy_tile_color": "",
    "esy_tile_opacity": 100,
}


class ResUsers(models.Model):
    _inherit = "res.users"

    esy_icon_size = fields.Selection(
        ESY_ICON_SIZES,
        string="Icon Size",
        default="medium",
        required=True,
        help="Size of the app icons on the home app launcher.",
    )
    esy_tile_size = fields.Selection(
        ESY_TILE_SIZES,
        string="App Tile Size",
        default="medium",
        required=True,
        help="Size of the app tiles (width and height) on the home app launcher.",
    )
    esy_name_size = fields.Selection(
        ESY_NAME_SIZES,
        string="App Name Size",
        default="medium",
        required=True,
        help="Font size of the app names under the launcher icons.",
    )
    esy_spacing = fields.Selection(
        ESY_SPACINGS,
        string="App Spacing",
        default="comfortable",
        required=True,
        help="Horizontal and vertical spacing between app tiles on the launcher.",
    )
    esy_launcher_columns = fields.Integer(
        string="Apps per Row",
        default=0,
        help="Number of apps in each launcher row. Leave 0 for automatic "
        "layout based on the screen width.",
    )
    esy_icon_px = fields.Integer(
        string="App Icon Size (px)",
        default=78,
        help="Launcher app tile size in pixels, set by the continuous "
        "slider in the appearance dialog (spec range 48-96).",
    )
    esy_launcher_bg_mode = fields.Selection(
        ESY_LAUNCHER_BG_MODES,
        string="Launcher Background",
        default="gradient",
        required=True,
        help="Launcher background: the spec mauve gradient, a custom "
        "colour, an uploaded image (under a mauve overlay), or hidden.",
    )
    esy_launcher_bg_color = fields.Char(
        string="Launcher Background Colour",
        default="#714B67",
        help="Custom launcher background colour (hex), used when the "
        "background mode is 'Custom colour'.",
    )
    esy_launcher_bg_image = fields.Binary(
        string="Launcher Background Image",
        attachment=True,
        help="Uploaded launcher background image, used when the "
        "background mode is 'Custom image'. Served only to its owner "
        "through the brand controller; never exposed in session_info.",
    )
    esy_tile_show = fields.Boolean(
        string="Show App Icon Card",
        default=True,
        help="Whether the card behind each launcher app icon is shown.",
    )
    esy_tile_color = fields.Char(
        string="App Icon Card Colour",
        help="Custom launcher icon-card colour (hex). Empty keeps the "
        "theme's card colour.",
    )
    esy_tile_opacity = fields.Integer(
        string="App Icon Card Opacity (%)",
        default=100,
        help="Launcher icon-card opacity, 0 (transparent) to 100.",
    )

    # Login security (owner order 2026-11-30, brand 19.0.6.1.0): an
    # account the owner opens for someone else (an employee, a
    # partner, a SaaS subscriber) starts life with a temporary
    # password the owner chose. This flag makes the account holder
    # replace that password at the very first login, before any app
    # opens (enforcement: models/ir_http.py's _dispatch gate +
    # controllers/force_password_change.py).
    #
    # DEFAULT TRUE is deliberate and is what the owner ordered —
    # "defaulting to true for users created through the admin UI/API
    # from now on". It cannot retro-flag anyone: the registry hook
    # (models/whitelabel.py, _apply_login_security) clears the flag
    # for EVERY user existing when this version first lands, exactly
    # once (guarded by a config-parameter marker), covering both the
    # fresh-install admin (created by base before this module loads)
    # and every pre-existing account on an upgraded database. Users
    # created afterwards carry the default; portal users created by
    # copying the portal template user inherit the template's stored
    # value (cleared), so self-signup/invite flows are not flagged.
    # Admins can untick it per user (e.g. a service account) or tick
    # it for an existing user (e.g. after a manual password reset).
    esy_force_password_change = fields.Boolean(
        string="Force Password Change on First Login",
        default=True,
        help="When set, this user must change their password at the "
        "next login before any application opens. Set automatically "
        "for new users and when an administrator sets a user's "
        "password through the Change Password action; cleared "
        "automatically once the user changes the password.",
    )

    # Password length policy (owner order 2026-11-30: «كلمة المرور
    # اكثر من ٨ ارقام» — more than 8 characters, i.e. a minimum of
    # 9). auth_password_policy is NOT installed in this product (not
    # in the 28 defaults, not on odoo2 — verified 2026-11-30), and
    # adding it would change the 167-module install footprint, so
    # the check lives here, at the single funnel every password set
    # passes through: _set_password is the inverse of the password
    # field, so admin creation, the admin Change Password wizard,
    # self-service change, the forced first-login change, signup and
    # email reset links all land in this one method. The registry
    # hook also pins the auth_password_policy.minlength parameter
    # to the same value, so if that module is ever installed its
    # own check and its JS meter agree with this rule.
    ESY_PASSWORD_MIN_LENGTH = 9

    def _esy_check_password_length(self, passwords):
        failures = []
        for password in passwords:
            if password and len(password) < self.ESY_PASSWORD_MIN_LENGTH:
                failures.append(
                    _(
                        "The password must be more than 8 characters long.",
                    )
                )
        if failures:
            raise UserError("\n\n ".join(failures))

    def _set_password(self):
        # Same shape as auth_password_policy's override (check the
        # plaintexts first, then let core hash and store them).
        self._esy_check_password_length(self.mapped("password"))
        super()._set_password()

    @property
    def SELF_WRITEABLE_FIELDS(self):
        # Core documents this property as the extension point for
        # preference fields: without it, a non-admin user could not
        # save appearance choices on their own record (the systray
        # appearance menu writes through a normal ORM write).
        return super().SELF_WRITEABLE_FIELDS + ESY_APPEARANCE_FIELDS

    def _esy_appearance(self):
        """The user's appearance preferences as a plain dict, with the
        spec defaults filled in for any unset/invalid value. Used by
        ir.http session_info so the web client needs no extra RPC."""
        self.ensure_one()
        prefs = {}
        for field_name, default in ESY_APPEARANCE_DEFAULTS.items():
            value = self[field_name]
            prefs[field_name] = value if value not in (None, False) else default
        # Boolean exception: False is a REAL saved value for the
        # icon-card toggle, not "unset" — the generic defaults loop
        # above would otherwise resurrect the card on every login.
        prefs["esy_tile_show"] = bool(self.esy_tile_show)
        columns = prefs["esy_launcher_columns"]
        if not isinstance(columns, int) or columns < 0 or columns > 12:
            prefs["esy_launcher_columns"] = 0
        # Slider (Phase B): clamp to the spec range; a record whose
        # slider was never moved off the default keeps following the
        # legacy three-step tile size, so saved sizings survive.
        icon_px = prefs["esy_icon_px"]
        if not isinstance(icon_px, int) or icon_px == 78:
            icon_px = ESY_ICON_PX_BY_STEP.get(prefs["esy_tile_size"], 78)
        prefs["esy_icon_px"] = min(96, max(48, icon_px))
        if prefs["esy_launcher_bg_mode"] not in dict(ESY_LAUNCHER_BG_MODES):
            prefs["esy_launcher_bg_mode"] = "gradient"
        color = prefs["esy_launcher_bg_color"] or ""
        if not (len(color) == 7 and color.startswith("#")):
            prefs["esy_launcher_bg_color"] = "#714B67"
        tile_color = prefs["esy_tile_color"] or ""
        if tile_color and not (len(tile_color) == 7 and tile_color.startswith("#")):
            prefs["esy_tile_color"] = ""
        opacity = prefs["esy_tile_opacity"]
        if not isinstance(opacity, int):
            opacity = 100
        prefs["esy_tile_opacity"] = min(100, max(0, opacity))
        # The image itself NEVER rides in session_info (binary data in
        # every page payload); only whether one exists. The client
        # fetches it from the owner-only controller route.
        prefs["esy_launcher_bg_image_set"] = bool(self.esy_launcher_bg_image)
        return prefs


class ChangePasswordUser(models.TransientModel):
    """Admin «Change Password» action → flag the account (19.0.6.1.0).

    Core's admin action is a distinct, cleanly hookable code path:
    change.password.wizard's lines call ``user_id._change_password``
    from ``change.password.user.change_password_button``. When an
    administrator sets a NEW password for SOMEONE ELSE through it,
    that password is by definition a temporary one the admin chose —
    so the account is flagged and its holder must replace it at the
    next login, exactly like a freshly created account. Lines whose
    target IS the acting user are excluded (an admin resetting their
    own password through the wizard must not flag themselves), and
    the self-service wizard (change.password.own) is a different
    model and is never hooked: changing your own password never
    flags you.
    """

    _inherit = "change.password.user"

    def change_password_button(self):
        targets = self.filtered(
            lambda line: line.new_passwd and line.user_id != self.env.user
        ).user_id
        super().change_password_button()
        if targets:
            targets.sudo().write({"esy_force_password_change": True})
