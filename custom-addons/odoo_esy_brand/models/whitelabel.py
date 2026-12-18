# SPDX-License-Identifier: LGPL-3.0-or-later
"""White-label data enforcement (owner order 2026-11-30, brand 19.0.5.10.0).

WHY A REGISTRY HOOK: most of what this round touches belongs to
modules that load AFTER odoo_esy_brand in the module graph (digest,
crm, portal, website are not brand dependencies, and brand must not
gain them — the install footprint is the product's). Data files
cannot reference those modules' records (the xmlids do not exist
yet when brand's data loads — a fresh-install gate proved exactly
that failure), so the enforcement runs from ``_register_hook``,
which Odoo calls once the whole registry — every module's Python
AND data — is loaded (odoo/modules/loading.py, "STEP 9"). It runs
on installs, upgrades and plain restarts alike, which makes the
white-label state self-healing. Every step is conditional (records
of absent modules are skipped via raise_if_not_found=False refs and
module-state checks) and idempotent (values already in their target
state are not rewritten; text substitutions never double-apply).
A failing step is logged at ERROR level and never blocks startup.

What it enforces:

- ir.config_parameter values (via set_param, the idempotent upsert,
  because the rows may already exist without an xmlid):
  ``web.web_app_name`` = "Odoo.ESY" (the PWA manifest name — web's
  WebManifest controller reads exactly this parameter),
  ``crm.iap.lead.enrich.setting`` = "manual" (CRM lead enrichment
  no longer runs automatically against Odoo IAP), and
  ``digest.default_digest_emails`` = "False" (new users are not
  subscribed to the periodic digest by default), and
  ``web.quick_login`` = "False" (19.0.5.11.0 — the login page's
  saved-user picker: the webclient stops storing last-connected
  users in the browser and purges the existing store; the picker
  component itself is removed by views/login_templates.xml).

- The Odoo Periodic Digest record is deactivated (the digest module
  itself stays installed — eight core apps depend on it), and the
  CRM lead-enrichment cron is deactivated (the other half of the
  enrichment switch; its settings rows are hidden by the views
  below).

- OdooBot (base.partner_root, the partner behind every bot message)
  is renamed "Odoo.ESY Assistant". Cosmetic only — the bot's logic
  is untouched. Doing it here also settles load order: mail's own
  data names the partner "OdooBot", and this hook runs after all
  data, so the brand name wins on fresh installs too.

- The three auth_signup invitation templates (new internal user,
  portal self-signup, portal invite): their stored bodies/subjects —
  in English AND in Arabic, both are translated fields stored per
  language — are cleaned of Odoo marketing ("Welcome to Odoo", the
  yourcompany.odoo.com fallback, the "12+ million users" pitch, the
  Odoo Tour link, the "Powered by Odoo" footer anchor) and rebranded
  to Odoo.ESY. Only the marketing fragments are touched; every
  functional expression (signup URL, validity window, company data)
  is preserved byte-for-byte. A final safety pass strips any
  remaining odoo.com anchor, keeping its inner text.

- Two inheritance views whose parents belong to later-loading
  modules are created/updated here (with brand xmlids, so upgrades
  find them again): the CRM settings inheritance that removes the
  Lead Enrichment / Lead Mining / Visits-to-Leads settings, and the
  portal record-sidebar inheritance that replaces its "Powered by"
  + Odoo-logo footer with an Odoo.ESY line. (The General Settings
  IAP rows live in views/whitelabel_settings_views.xml instead —
  base_setup always loads before brand.)

- Website records, ONLY when the website module is installed: a
  website still carrying the stock name "My Website" is renamed to
  "Odoo.ESY" (which also fixes the login page title), and its
  favicon is set to this module's own icon.
"""

import base64
import logging
import os
import re

from odoo import api, models
from odoo.modules.module import get_module_path

_logger = logging.getLogger(__name__)

BRAND_NAME = "Odoo.ESY"

SIGNUP_TEMPLATE_XMLIDS = (
    "auth_signup.set_password_email",
    "auth_signup.mail_template_user_signup_account_created",
    "auth_signup.portal_set_password_email",
)

# Ordered (regex, replacement) pairs applied to template bodies.
# The (?!\.ESY) guards keep the substitutions idempotent: a second
# run must not turn "Odoo.ESY" into "Odoo.ESY.ESY".
_BODY_REGEX_SUBS = (
    # The "Odoo Tour" marketing sentence, English and Arabic.
    (
        r"Have a look at the <a[^>]*odoo\.com/page/tour[^>]*>"
        r"Odoo Tour</a> to discover the tool\.",
        "",
    ),
    (
        r"ألقِ نظرة على <a[^>]*odoo\.com/page/tour[^>]*>"
        r"جولة أودو</a> لاستكشاف الأداة\.",
        "",
    ),
    (r"Welcome to Odoo(?!\.ESY)", "Welcome to Odoo.ESY"),
    # "Powered by <a ...odoo.com utm...>Odoo</a>" footer anchors
    # (href and t-attf-href variants, both languages share the markup).
    (
        r"<a[^>]*(?:href|t-attf-href)=\"https://www\.odoo\.com"
        r"\?utm_source=db[^\"]*\"[^>]*>[^<]*</a>",
        "Odoo.ESY",
    ),
    # Safety net: any other odoo.com anchor keeps only its text.
    (r"<a[^>]*odoo\.com[^>]*>([^<]*)</a>", r"\1"),
)

# Ordered literal (old, new) pairs applied to template bodies.
_BODY_LITERAL_SUBS = (
    # The "12+ million users" pitch, English and Arabic.
    (
        "Never heard of Odoo? It’s an all-in-one business software "
        "loved by 12+ million users. It will considerably improve "
        "your experience at work and increase your productivity.",
        "",
    ),
    (
        "لم تسمع بأودو من قبل؟ أودو هو برنامج متكامل للأعمال يعشقه "
        "أكثر من 12 مليون مستخدم في كافة أنحاء العالم. سوف تتمكن عن "
        "طريقه من تحسين تجربتك وزيادة انتاجيتك بشكل لا يصدق!",
        "",
    ),
    ("to connect on Odoo.", "to connect on Odoo.ESY."),
    ("للاتصال على أودو.", "للاتصال على Odoo.ESY."),
    ("Your Odoo domain is:", "Your Odoo.ESY address is:"),
    ("نطاق أودو الخاص بك هو:", "عنوان Odoo.ESY الخاص بك هو:"),
    ("Enjoy Odoo!", "Enjoy!"),
    ("استمتع بأودو!", "استمتع!"),
    # Editor-only fallback text of the base-URL anchor.
    ("http://yourcompany.odoo.com", ""),
)

# (regex, replacement) pairs applied to template subjects.
_SUBJECT_REGEX_SUBS = (
    (
        r"invites you to connect to Odoo(?!\.ESY)",
        "invites you to connect to Odoo.ESY",
    ),
    ("للاتصال بأودو", "للاتصال بـ Odoo.ESY"),
)

# Inheritance views created from the hook because their parents
# belong to modules loading after brand. Arch strings mirror the
# records a data file would have created.
_CRM_SETTINGS_ARCH = """
<data>
    <xpath expr="//setting[.//field[@name='module_crm_iap_enrich']]" position="replace"/>
    <xpath expr="//setting[@id='crm_iap_mine_settings']" position="replace"/>
    <xpath expr="//setting[@id='website_crm_iap_reveal_settings']" position="replace"/>
</data>
"""

_PORTAL_SIDEBAR_ARCH = """
<data>
    <xpath expr="//div[hasclass('o_portal_sidebar_content')]//div[hasclass('text-muted')]" position="replace">
        <div class="d-none d-lg-block mt-5 small text-center text-muted">Odoo.ESY</div>
    </xpath>
</data>
"""


def _clean_body(body):
    for pattern, replacement in _BODY_REGEX_SUBS:
        body = re.sub(pattern, replacement, body)
    for old, new in _BODY_LITERAL_SUBS:
        body = body.replace(old, new)
    return body


def _clean_subject(subject):
    for pattern, replacement in _SUBJECT_REGEX_SUBS:
        subject = re.sub(pattern, replacement, subject)
    return subject


class EsyWhitelabel(models.AbstractModel):
    _name = "odoo_esy_brand.whitelabel"
    _description = "Odoo.Esy white-label data enforcement"

    def _register_hook(self):
        super()._register_hook()
        self.apply_whitelabel_data()

    @api.model
    def apply_whitelabel_data(self):
        steps = (
            self._apply_config_parameters,
            self._apply_silenced_records,
            self._apply_signup_templates,
            self._apply_optional_views,
            self._apply_website_branding,
            self._apply_login_security,
        )
        for step in steps:
            try:
                step()
            except Exception:
                _logger.exception(
                    "Odoo.Esy white-label step %s failed", step.__name__
                )
        return True

    @api.model
    def _apply_config_parameters(self):
        params = self.env["ir.config_parameter"].sudo()
        # PWA manifest name (web's WebManifest reads web.web_app_name).
        params.set_param("web.web_app_name", BRAND_NAME)
        # CRM IAP lead enrichment: manual only, never automatic.
        params.set_param("crm.iap.lead.enrich.setting", "manual")
        # Periodic digest: new users are not subscribed by default.
        params.set_param("digest.default_digest_emails", "False")
        # Login saved-user picker off (19.0.5.11.0): with
        # web.quick_login false, session_info reports it and
        # @web/core/user purges the `web.lastConnectedUser`
        # localStorage store instead of appending the just-logged-in
        # account — nothing is left for the (already template-removed)
        # web.user_switch component to offer. See
        # views/login_templates.xml.
        params.set_param("web.quick_login", "False")

    @api.model
    def _apply_login_security(self):
        """Login security (owner order 2026-11-30, brand 19.0.6.1.0).

        Two enforcements:

        - ONE-TIME clear of esy_force_password_change for every user
          existing when this version first lands. The field defaults
          to True (the owner's rule for NEW admin-created accounts),
          so without this step the column fill on upgrade — and the
          base-created admin on a fresh install — would retro-flag
          people who chose their own passwords long ago, which the
          owner explicitly forbade. The registry hook runs after ALL
          modules' data on installs and upgrades alike, and the
          config-parameter marker makes the clear run exactly once
          per database; accounts created afterwards are unaffected.
        - Pin auth_password_policy.minlength to 9 (the owner's
          «more than 8» rule, enforced in models/res_users.py). The
          module is not installed in this product; the parameter is
          inert while it is absent and keeps its own check and JS
          meter consistent if it is ever installed.
        """
        params = self.env["ir.config_parameter"].sudo()
        params.set_param("auth_password_policy.minlength", "9")
        marker = "odoo_esy_brand.force_pw_clear_19_0_6_1_0"
        if params.get_param(marker) == "done":
            return
        # active_test=False matters: the system accounts
        # (__system__, public, portal template) are inactive, and
        # the owner's rule is that NO pre-existing account — active
        # or not — keeps the flag from the column fill.
        users = (
            self.env["res.users"]
            .sudo()
            .with_context(active_test=False)
            .search([("esy_force_password_change", "=", True)])
        )
        if users:
            users.write({"esy_force_password_change": False})
        params.set_param(marker, "done")

    @api.model
    def _apply_silenced_records(self):
        digest = self.env.ref(
            "digest.digest_digest_default", raise_if_not_found=False
        )
        if digest and digest.state != "deactivated":
            digest.sudo().write({"state": "deactivated"})
        cron = self.env.ref(
            "crm_iap_enrich.ir_cron_lead_enrichment",
            raise_if_not_found=False,
        )
        if cron and cron.active:
            cron.sudo().write({"active": False})
        partner = self.env.ref("base.partner_root", raise_if_not_found=False)
        if partner and partner.name != "Odoo.ESY Assistant":
            partner.sudo().write({"name": "Odoo.ESY Assistant"})

    @api.model
    def _apply_signup_templates(self):
        if "mail.template" not in self.env:
            return
        langs = ["en_US"]
        if self.env["res.lang"].search(
            [("code", "=", "ar_001"), ("active", "=", True)]
        ):
            langs.append("ar_001")
        for xmlid in SIGNUP_TEMPLATE_XMLIDS:
            template = self.env.ref(xmlid, raise_if_not_found=False)
            if not template:
                continue
            for lang in langs:
                localized = template.with_context(lang=lang)
                vals = {}
                body = str(localized.body_html or "")
                cleaned = _clean_body(body)
                if cleaned != body:
                    vals["body_html"] = cleaned
                subject = str(localized.subject or "")
                cleaned_subject = _clean_subject(subject)
                if cleaned_subject != subject:
                    vals["subject"] = cleaned_subject
                if vals:
                    localized.write(vals)

    @api.model
    def _apply_optional_views(self):
        self._ensure_inherit_view(
            xmlid_name="res_config_settings_hide_crm_iap",
            view_name="res.config.settings.view.form.inherit.odoo_esy_brand.whitelabel.crm",
            model="res.config.settings",
            parent_xmlid="crm.res_config_settings_view_form",
            arch=_CRM_SETTINGS_ARCH,
        )
        self._ensure_inherit_view(
            xmlid_name="portal_record_sidebar_esy",
            view_name="Odoo.Esy Portal Record Sidebar",
            model=None,
            parent_xmlid="portal.portal_record_sidebar",
            arch=_PORTAL_SIDEBAR_ARCH,
            qweb_key="odoo_esy_brand.portal_record_sidebar_esy",
        )

    @api.model
    def _ensure_inherit_view(
        self, xmlid_name, view_name, model, parent_xmlid, arch, qweb_key=None
    ):
        parent = self.env.ref(parent_xmlid, raise_if_not_found=False)
        if not parent:
            return
        vals = {
            "name": view_name,
            "model": model,
            "inherit_id": parent.id,
            "priority": 99,
            "arch": arch,
        }
        if qweb_key:
            vals["type"] = "qweb"
            vals["key"] = qweb_key
        existing = self.env.ref(
            "odoo_esy_brand." + xmlid_name, raise_if_not_found=False
        )
        if existing:
            drift = {
                key: value
                for key, value in vals.items()
                if getattr(existing, key, None) != value
                and not (key == "arch" and (existing.arch or "").strip() == value.strip())
            }
            if drift:
                existing.sudo().write(drift)
            return
        view = self.env["ir.ui.view"].sudo().create(vals)
        self.env["ir.model.data"].sudo().create(
            {
                "name": xmlid_name,
                "module": "odoo_esy_brand",
                "model": "ir.ui.view",
                "res_id": view.id,
                "noupdate": True,
            }
        )

    @api.model
    def _apply_website_branding(self):
        installed = self.env["ir.module.module"].search(
            [("name", "=", "website"), ("state", "=", "installed")],
            limit=1,
        )
        if not installed:
            return
        icon_b64 = None
        module_path = get_module_path("odoo_esy_brand")
        icon_path = (
            os.path.join(module_path, "static/description/icon.png")
            if module_path
            else None
        )
        if icon_path and os.path.exists(icon_path):
            with open(icon_path, "rb") as icon_file:
                icon_b64 = base64.b64encode(icon_file.read())
        for website in self.env["website"].search([]):
            vals = {}
            if website.name == "My Website":
                vals["name"] = BRAND_NAME
            if icon_b64 and website.favicon != icon_b64:
                vals["favicon"] = icon_b64
            if vals:
                website.write(vals)
