{
    "name": "Odoo.Esy Brand",
    "summary": "Odoo.Esy product identity and design system: central colour tokens, dark/light themes and per-user launcher sizes over Minimalism",
    "version": "19.0.6.8.2",
    "category": "Themes/Backend",
    "author": "Odoo.Esy",
    "website": "https://odoo.esy",
    "license": "LGPL-3",
    "icon": "odoo_esy_brand/static/description/icon.png",
    "description": """
Odoo.Esy Brand is the product identity layer for Odoo.Esy, an
Arabic-first business-management system for small and medium companies
(sales, accounting, inventory, WhatsApp and HR sharing the same data,
cloud or on the client's own server, multi-company, scalable by adding
apps without rebuilding the system).

It is a thin layer on top of Minimalism, which stays the technical
theme base and is NOT modified by this module:

- The Odoo Enterprise visual identity, extracted pixel-by-pixel
  from the owner's reference screenshots of a live Enterprise
  instance (see the Design System note below for the palettes).
- Arabic-first system font stack. No webfont is downloaded and no
  external CDN is used: "Segoe UI", Tahoma, "Noto Kufi Arabic",
  "Noto Naskh Arabic", with a generic sans-serif fallback.
- An Enterprise-style app launcher: one flat background colour
  (the measured gradient's darkest stop at night, its dominant
  lavender by day — flattened by owner order 2026-11-29), small
  rounded tiles with the apps' original coloured icons and their
  names below, so the home screen reads as Odoo.Esy.

How the accent override works (read before changing it):
Minimalism applies its admin accent preset as INLINE styles on <body>
(see minimalism_theme/static/src/js/preferences.js, applyPreferences),
and inline styles beat ordinary stylesheet rules. This module therefore
declares its --min-accent variables with !important, which is the only
stylesheet mechanism that overrides a non-!important inline custom
property. Consequence, by design: while Odoo.Esy Brand is installed,
the accent preset chosen in Settings -> Minimalism has no visible
effect. That is intentional for Phase 6 (one product identity), and
the clean long-term alternative -- adding an "esy" preset to
Minimalism's ACCENT_PRESETS (preferences.js + theme_config.py +
res_config_settings_views.xml) -- is documented in README.md and
requires a deliberate change to the third-party theme, so it was NOT
done here.

Install order: install minimalism_theme first, then odoo_esy_brand.
Both must stay installed; removing Minimalism removes the theme this
layer styles. web_dark_mode must NOT be installed together with
Minimalism (see logs/phase6-7.md).

Design System (19.0.3.0.0, Enterprise-Look v2, 2026-11-28):
static/src/css/design_system.css is the single source of colour for
the whole product: --esy-ds-* design tokens carrying the Odoo
Enterprise palette MEASURED from the owner's reference screenshots
(dark: bg #272938, deep chrome #1A1D26, mauve buttons #714060, teal
#1F8E87, green badges #10A75A, launcher gradient #012B39 -> #080A19;
light: bg #F8F7F8, cards #FFFFFF, control band #FAFBFD, mauve
#714060, teal #3E7C74, lavender launcher gradient #D2D2E4 ->
#E6E4ED), a re-anchoring of Minimalism's --min-* variables onto
those tokens, component rules for every view family, an
Enterprise-geometry app launcher (small tiles, original icons,
names below) whose tile/icon/name/spacing/column sizes are CSS
variables, and dark-mode routing for custom addons that hard-code
light surfaces. The launcher sizes are per-user preferences
(res.users esy_* fields, Preferences dialog + systray appearance
menu), restored at login through session_info. Mode switching
remains Minimalism's single system. The full pixel extraction and
plan: your_files/odoo-esy-enterprise-look-v2/
REFERENCE-ANALYSIS-AND-PLAN.md.

White-label execution round (19.0.5.10.0, owner order
2026-11-30 — the system's name is Odoo.ESY): the HIDE + REPLACE
package of the white-label audit, executed in this layer only.
"Powered by Odoo" is replaced by an Odoo.ESY line in the login
layout, the frontend copyright bar (web.brand_promotion — covers
portal, website and error pages), both outgoing-mail layouts and
the portal record sidebar (logo image included). The three
auth_signup invitation templates are cleaned of Odoo marketing in
English and Arabic. The Odoo Periodic Digest is deactivated and
its default subscription off; CRM IAP lead enrichment is switched
to manual, its cron deactivated, and the IAP surfaces (credits
block, Partner Autocomplete, SMS credits, Lead
Enrichment/Mining/Reveal) are removed from Settings
(views/whitelabel_settings_views.xml for General Settings; the CRM
inheritance is created by the hook). Everything that touches
records of modules loading after this one (digest, crm, portal,
website, the signup templates) is enforced from a registry hook
(models/whitelabel.py, _register_hook — it runs once the whole
registry is loaded, on installs, upgrades and restarts, because
data files cannot reference those modules' records on a fresh
install).
OdooBot is renamed "Odoo.ESY Assistant". The user menu's «Help»
item is retargeted from odoo.com documentation to the same
owner-controlled portal address as «باقتي». The PWA manifest
carries the Odoo.ESY name (web.web_app_name parameter) and the
brand icon (controllers/webmanifest.py). Apps searches with
module_type 'industries' are answered from the local registry
only — apps.odoo.com is never contacted (models/ir_module.py).
When the website module is installed, a still-default "My
Website" record is renamed Odoo.ESY and given the brand favicon.
NOT in this round (awaiting the owner's separate word): deleting
the website bundle or any other module.

Login security (19.0.6.1.0, owner order 2026-11-30): three
pieces. (1) The login field is labelled «Username or email»
(«اسم المستخدم أو البريد الإلكتروني», placeholder «أدخل اسم
المستخدم أو البريد الإلكتروني») and the password placeholder is
«أدخل كلمة المرور» — presentation only, the field stays `login`
and authentication is unchanged (views/login_templates.xml, both
login variants). (2) res.users gains esy_force_password_change,
defaulting to True for new accounts and also set when an admin
sets another user's password through the Change Password wizard
(models/res_users.py): an ir.http dispatch gate
(models/ir_http.py) bounces a flagged, logged-in user to a
mandatory change screen (controllers/force_password_change.py)
before any backend endpoint runs, until the password is changed
and the flag clears. Existing users are NEVER retro-flagged: the
registry hook clears the flag once for every account existing
when this version lands (models/whitelabel.py). (3) Passwords
must be MORE than 8 characters (minimum 9), enforced server-side
in _set_password — the one funnel admin creation, admin reset,
self-service change, the forced change, signup and email reset
all pass through. auth_password_policy is not installed in this
product and stays out of the install footprint; its minlength
parameter is pinned to 9 from the same hook so it would agree if
ever installed.

Phone length rule (19.0.6.2.0, owner order 2026-11-30): a
partner phone number must not exceed nine digits («رقم الهاتف
نشتيه ما يزيد عن تسعة ارقام») — Yemeni national numbers are
9 digits, and the +967 international form is accepted as those
same 9 behind the country code. Enforced as a model constraint
on res.partner.phone (models/res_partner.py) — the only phone
field left in Odoo 19, `mobile` having been removed — so the
partner form, the API, imports and the partner created behind
user creation all obey the same rule. The constraint fires only
when `phone` itself is written, so a pre-existing partner whose
stored number breaks the rule keeps every other field editable;
only entering another bad number is refused, and fixing the
number to a valid one always saves. Existing data is never
rewritten by this rule (odoo2 carried exactly two violating
test numbers when it shipped, counted in the round's report).

Navbar app-menu items compact (19.0.6.4.0, owner order
2026-11-30: «القوايم في الشريط صغرها شويه — عند النقر او مر
الموس»): the app brand + menu-section entries in the mauve top
navbar now sit a bit tighter — horizontal padding 12px -> 8px,
font-size 14px -> 13px — and the same geometry is re-declared
for :hover/:active/:focus and the dropdown-open (.show) toggle
in design_system.css, so a menu item can never grow or shift
when hovered or clicked. Gate measurement before the change
showed rest == hover == open geometry already (only the hover
background changes), so the rule locks that no-growth behaviour
in while shrinking the resting size. Systray entries and
dropdown-menu items are untouched; the 46px mauve navbar and
its colours are unchanged; applies in light + dark, RTL + LTR.

Report-preview timestamp fix (19.0.6.3.0, owner report
2026-11-30): the brand report footer (and core's internal
layout) prints the render time via ``context_timestamp``,
a value ONLY report-action renders inject
(``ir.actions.report._render_template``). The document-layout
wizard's live preview renders through
``ir.ui.view._render_template`` directly, so opening that
wizard — which the invoice Send & Print flow does — died with
``KeyError: 'context_timestamp'`` and Odoo's generic error
dialog, while the invoice PDF itself printed fine.
models/ir_ui_view.py now mirrors core's injection for direct
view renders, only when the caller provided no value, so
report-action renders are untouched and every preview path
gains the missing name.

Duplicate appearance item removed (19.0.6.0.4, owner order
2026-11-30): the user menu carried two appearance entries —
Minimalism's «المظهر» (its smaller theme dialog) beside brand's
«إعدادات المظهر» (the full dialog, moved in from the topbar in
19.0.6.0.3). The owner ordered the duplicate away («احذف المظهر
وخلي اعدادت المظهر»): user_menu.js now also unregisters
minimalism_theme's "minimalism_theme.appearance" entry from the
user_menuitems registry. The foreign module's files are not
edited (hide via the brand layer, as with "odoo_account" above);
Minimalism's settings-page appearance blocks and its night-mode
systray button are untouched, and «إعدادات المظهر» is unchanged.

Login contrast fix (19.0.6.0.2, owner photo 2026-11-30): with the
website module installed, core website's login_layout replaces
web.login_layout and the form lands in .oe_website_login_container
with no .card.o_database_list element — the 19.0.6.0.0 white-card
rule matched nothing there, leaving ink labels at 2.13:1 on the
mauve body gradient. The container now carries the same white card
treatment, login placeholders are darkened to #595959 (7.0:1), and
inputs get a mauve focus ring; every login text element on both
variants now meets WCAG AA. Details in views/login_templates.xml.

UI-spec adoption (19.0.6.0.0, owner-approved plan + W1b remedies
R1-R7): the adopted Enterprise UI spec PDF is now the identity —
mauve #714B67 navbar (46px, white text, 80% inactive on the resting
mauve only), mauve links/focus/active with teal #00A09D reserved
for success/progress and the list-view Create button in darkened
AA teal #007A76, spec surfaces/text/borders, D3 neutral dark
(#212529/#2A2A30/#343A40/#495057, #C9A8C0 dark text mauve, #9D7A94
surfaces only, dark danger text #FF8787), launcher mauve gradient
with per-user background (gradient/colour/image/hidden) and
icon-card (show/colour/opacity) settings, a continuous 48-96px
icon slider (D4), form sheet 1100px/24px, mauve statusbar chevrons
and notebook tabs, list header #F8F9FA + selected row #F1E6EE,
kanban 6px/12px/8px, spec badges/toasts/modals, Arabic :lang(ar)
line-height 1.8 with letter-spacing disabled, follow-device mode
option (D9), a styled 400px login card, and Noto Kufi Arabic
bundled via @font-face in web.report_assets_common so PDFs carry
shaped Arabic on any host image.

Login saved-user picker removed (19.0.5.11.0, owner order
2026-11-30): Odoo 19's /web/login renders a `web.user_switch`
component fed by the browser's `web.lastConnectedUser` localStorage
store (accounts appended by the webclient after each login, gated
by the `web.quick_login` flag) — after a logout it offered a
«Choose a user» list (2+ accounts) or button (1 account) instead of
the plain form. The owner wants the plain email+password form,
always, for everyone. views/login_templates.xml removes the
component from web.login and pins the form's class (its conditional
`d-none` existed only for the switcher), and the registry hook in
models/whitelabel.py sets `web.quick_login` = "False" so the store
is never written again and any leftover store is purged on the next
webclient load. Login, wrong-password errors, the signup link and
the Reset Password flow are untouched.

Enterprise settings rows hidden (19.0.5.9.0, owner order
2026-11-30): every app's Settings carried Enterprise-only options
badged «للمؤسسات»; the ELv2 rule hid only the badge, leaving the
rows clickable into the odoo.com upgrade ad. One mechanism-based
CSS rule in design_system.css now hides the whole row:
.o_setting_box:has(.o_enterprise_label) — core appends that badge
inside the label of exactly the settings whose field uses the
upgrade_boolean widget, so the rule covers all apps (45 such
settings in core views) with no field-name list. UI only: fields,
stored values and install behaviour are untouched, and the upgrade
dialog becomes unreachable from Settings. The one marker-less
variant (pos_self_order's upgrade_selection, no badge, not in the
default set) is documented in the CSS comment, not hacked by name.

White-label user menu (19.0.5.8.0, owner order 2026-11-30): the
stock «My Odoo.com Account» user-menu item is unregistered for every
user (static/src/js/user_menu.js removes web's "odoo_account" entry
from the user_menuitems registry), and a «My Package» («باقتي»)
item takes its slot above Log out. Its target is the config
parameter odoo_esy_brand.portal_url (default "/odoo" — the launcher
home, seeded by data/portal_url.xml as noupdate): an internal path
navigates in the same tab, a full http(s) URL opens in a new tab,
so the owner activates the final portal address later by pasting it
into Settings -> Odoo.Esy («رابط موقعنا (زر باقتي)») with no code
change. The value reaches the client through session_info
(models/ir_http.py); users never read ir.config_parameter directly.

Apps owner-only (19.0.5.7.0, owner order 2026-11-30): the «Apps»
(module manager) menus are restricted to the new group
odoo_esy_brand.group_apps_owner («التطبيقات — المالك فقط») by full
replacement of the menus' group_ids (security/groups.xml +
data/apps_menu_restriction.xml). Administration/Settings rights alone
no longer open Apps, so a manager working beside the owner cannot
uninstall or disable modules; membership is manual per user. The data
file is non-noupdate, so upgrades re-enforce it. The dependency on
base_install_request is load-bearing, do NOT remove it: that core
auto-installed module CLEARS the groups of base.menu_management (its
"request access" design makes the Apps root visible to everyone), and
it loads after this module unless the dependency forces the order —
with the dependency, this module's restriction is applied last and
wins (verified empirically in the 19.0.5.7.0 gate: without it the root
menu ended with empty groups).

Global Search (19.0.4.0.0, owner spec 2026-11-28): Odoo's own
command palette (Ctrl+K) is extended with apps/menus plus record
results (customers, sales orders, products, customer invoices —
five per type, name_search under the user's own rights), and
typing a single letter anywhere in the backend opens the palette
with that letter as the query. The launcher's own search pill is
hidden by one CSS rule in design_system.css; per-view search
bars are untouched.
""",
    "depends": ["web", "minimalism_theme", "base_install_request"],
    "data": [
        "security/groups.xml",
        "data/apps_menu_restriction.xml",
        "data/portal_url.xml",
        "views/web_layout.xml",
        "views/login_templates.xml",
        "views/whitelabel_templates.xml",
        "views/whitelabel_settings_views.xml",
        "views/res_users_views.xml",
        "views/res_config_settings_views.xml",
        "views/report_layout.xml",
    ],
    "assets": {
        "web.assets_backend": [
            "odoo_esy_brand/static/src/css/odoo_esy_brand.css",
            "odoo_esy_brand/static/src/css/design_system.css",
            "odoo_esy_brand/static/src/js/title.js",
            "odoo_esy_brand/static/src/js/user_menu.js",
            "odoo_esy_brand/static/src/js/appearance.js",
            "odoo_esy_brand/static/src/js/global_search.js",
            "odoo_esy_brand/static/src/js/no_odoo_prompts.js",
            "odoo_esy_brand/static/src/js/apps_menu_direct.js",
            "odoo_esy_brand/static/src/xml/navbar_apps_menu.xml",
            "odoo_esy_brand/static/src/xml/appearance.xml",
            "odoo_esy_brand/static/src/xml/global_search.xml",
        ],
        "web.report_assets_common": [
            "odoo_esy_brand/static/src/css/report_esy.css",
        ],
    },
    "installable": True,
    "application": False,
    "auto_install": False,
}
