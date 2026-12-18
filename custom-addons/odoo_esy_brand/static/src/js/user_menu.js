/** @odoo-module **/
// SPDX-License-Identifier: LGPL-3.0-or-later
//
// White label (owner order 2026-11-30): the stock «My Odoo.com
// Account» user-menu item (web's user_menu_items.js, registry key
// "odoo_account", sequence 60) sends the customer out of the product
// to Odoo's own site, so it is unregistered here for every user —
// the menu never renders it. A «My Package» («باقتي») item takes
// the same slot (sequence 60, just above Log out); every other item
// and its order are untouched.
//
// The target comes from session_info (odoo_esy_portal_url, fed by
// the ir.config_parameter odoo_esy_brand.portal_url — editable by
// the owner in Settings -> Odoo.Esy, see
// models/res_config_settings.py): an internal path (the default
// "/odoo", the launcher home) navigates in the SAME tab, while a
// full http(s) URL (the final portal address, activated later by
// the owner) opens in a NEW tab — retargeting is a settings change,
// never a code change.

import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { browser } from "@web/core/browser/browser";
import { session } from "@web/session";
import { EsyAppearanceDialog } from "./appearance";

const userMenuItems = registry.category("user_menuitems");

if (userMenuItems.contains("odoo_account")) {
    userMenuItems.remove("odoo_account");
}

// Owner order 2026-12-11: no Odoo install prompts anywhere — the
// «Install App» (تثبيت التطبيق) user-menu item goes too.
if (userMenuItems.contains("install_pwa")) {
    userMenuItems.remove("install_pwa");
}

// One appearance item only (19.0.6.0.4, owner order 2026-11-30):
// minimalism_theme registers its own «Appearance» («المظهر»,
// registry key "minimalism_theme.appearance", sequence 55) opening
// MinAppearanceDialog — a smaller theme dialog (density + the
// Minimalism toggle). Since 19.0.6.0.3 this menu also carries
// brand's «Appearance Settings» («إعدادات المظهر», sequence 57)
// opening the full EsyAppearanceDialog, and the owner ordered the
// duplicate away: «احذف المظهر وخلي اعدادت المظهر». The foreign
// module's files are NOT edited (standing white-label rule: hide
// via the brand layer) — its registration is removed here instead.
// brand depends on minimalism_theme, so its assets load first and
// the key is present by the time this runs. Scope is the menu item
// only: Minimalism's settings-page appearance blocks and its
// night-mode systray button (sequence 35) are untouched, and
// nothing else in the tree links to MinAppearanceDialog (verified:
// the registration is its only reference).
if (userMenuItems.contains("minimalism_theme.appearance")) {
    userMenuItems.remove("minimalism_theme.appearance");
}

function openPortalTarget() {
    const url = session.odoo_esy_portal_url;
    if (!url) {
        return;
    }
    if (/^https?:\/\//i.test(url)) {
        browser.open(url, "_blank");
    } else {
        browser.location.href = url;
    }
}

function myPackageItem(env) {
    return {
        type: "item",
        id: "esy_my_package",
        description: _t("My Package"),
        callback: openPortalTarget,
        sequence: 60,
    };
}

userMenuItems.add("esy_my_package", myPackageItem, { force: true });

// White label (19.0.5.10.0): the stock «Help» item opens Odoo's own
// documentation site (session.support_url). It keeps its slot
// (sequence 20), label and icon, but is retargeted to the same
// owner-controlled address as «باقتي» (the portal_url parameter):
// today that is the system's home page; when the owner activates
// the final portal address, Help goes there too — no code change.
// Registered only when the stock item exists (support_url set).
if (userMenuItems.contains("support")) {
    userMenuItems.remove("support");
    userMenuItems.add(
        "support",
        (env) => ({
            type: "item",
            id: "support",
            description: _t("Help"),
            href: session.odoo_esy_portal_url || session.support_url,
            callback: openPortalTarget,
            sequence: 20,
        }),
        { force: true }
    );
}

// Appearance settings (19.0.6.0.3, owner order 2026-11-30): the
// appearance dialog used to hang on a sliders button in the topbar
// systray (registry key "odoo_esy_brand.appearance", sequence 36,
// immediately beside the AI assistant icon). The owner ordered the
// button out of the topbar and into this menu, so the systray
// registration is gone (see appearance.js) and this item opens the
// very same EsyAppearanceDialog. Sequence 57 places it in the same
// block as the other personal items: below «تفضيلاتي» and above
// «باقتي» (60) and Log out (70). The label is «Appearance
// Settings» — not plain «Appearance» — because Minimalism's item
// carried that plainer name; since 19.0.6.0.4 that item is removed
// above on the owner's order, leaving this as the menu's only
// appearance entry. The systray button was visible to every
// signed-in user with no group restriction, so this item carries
// none either: the audience is unchanged, and the dialog only ever
// edits the current user's own preferences.
function appearanceSettingsItem(env) {
    return {
        type: "item",
        id: "esy_appearance_settings",
        description: _t("Appearance Settings"),
        callback: () => env.services.dialog.add(EsyAppearanceDialog),
        sequence: 57,
    };
}

userMenuItems.add("esy_appearance_settings", appearanceSettingsItem, { force: true });
