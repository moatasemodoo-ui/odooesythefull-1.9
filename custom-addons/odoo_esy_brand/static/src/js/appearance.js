/** @odoo-module **/
// SPDX-License-Identifier: LGPL-3.0-or-later
//
// Odoo.Esy Design System — per-user app-launcher appearance.
//
// The server side is five preference fields on res.users (see
// models/res_users.py). This file is the client half:
//   * a service that reads the saved values from session_info at boot
//     and paints them onto <body> as data-esy-* attributes plus the
//     --esy-launcher-cols variable, so the design-system CSS can size
//     the launcher with zero extra RPC and no first-paint flash;
//   * an appearance dialog where the user changes sizes/spacing/
//     columns (and day/night, delegated to the Minimalism service,
//     which stays the single mode system). Until 19.0.6.0.3 the
//     dialog hung on a sliders button in the topbar systray
//     (sequence 36, beside the AI assistant icon); the owner ordered
//     it out of the topbar and into the user menu, where
//     user_menu.js now registers the «إعدادات المظهر» item that
//     opens this same dialog. Every change applies instantly AND is
//     written back to the user's own record, so it survives logout
//     and follows the user to any browser. One user's values live on
//     their own record only.

import { Component, reactive, useState } from "@odoo/owl";
import { Dialog } from "@web/core/dialog/dialog";
import { _t } from "@web/core/l10n/translation";
import { user } from "@web/core/user";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { session } from "@web/session";

export const ESY_APPEARANCE_DEFAULTS = Object.freeze({
    esy_icon_size: "medium",
    esy_tile_size: "medium",
    esy_name_size: "medium",
    esy_spacing: "comfortable",
    esy_launcher_columns: 0,
    // UI-spec adoption (19.0.6.0.0, Phase B): continuous icon slider
    // (48-96px, D4 tile box), launcher background + icon-card settings.
    esy_icon_px: 78,
    esy_launcher_bg_mode: "gradient",
    esy_launcher_bg_color: "#714B67",
    esy_launcher_bg_image_set: false,
    esy_tile_show: true,
    esy_tile_color: "",
    esy_tile_opacity: 100,
});

const BG_MODES = ["gradient", "color", "image", "hidden"];
const HEX = /^#[0-9a-fA-F]{6}$/;

const SELECTIONS = {
    esy_icon_size: ["small", "medium", "large"],
    esy_tile_size: ["small", "medium", "large"],
    esy_name_size: ["small", "medium", "large"],
    esy_spacing: ["compact", "comfortable", "wide"],
};

export function normalizeAppearance(value) {
    const input = value && typeof value === "object" ? value : {};
    const prefs = { ...ESY_APPEARANCE_DEFAULTS };
    for (const [field, allowed] of Object.entries(SELECTIONS)) {
        if (allowed.includes(input[field])) {
            prefs[field] = input[field];
        }
    }
    const columns = Number(input.esy_launcher_columns);
    if (Number.isInteger(columns) && columns >= 0 && columns <= 12) {
        prefs.esy_launcher_columns = columns;
    }
    const px = Number(input.esy_icon_px);
    if (Number.isFinite(px)) {
        prefs.esy_icon_px = Math.min(96, Math.max(48, Math.round(px)));
    }
    if (BG_MODES.includes(input.esy_launcher_bg_mode)) {
        prefs.esy_launcher_bg_mode = input.esy_launcher_bg_mode;
    }
    if (HEX.test(input.esy_launcher_bg_color || "")) {
        prefs.esy_launcher_bg_color = input.esy_launcher_bg_color;
    }
    prefs.esy_launcher_bg_image_set = Boolean(input.esy_launcher_bg_image_set);
    if (typeof input.esy_tile_show === "boolean") {
        prefs.esy_tile_show = input.esy_tile_show;
    }
    if (input.esy_tile_color === "" || HEX.test(input.esy_tile_color || "")) {
        prefs.esy_tile_color = input.esy_tile_color || "";
    }
    const opacity = Number(input.esy_tile_opacity);
    if (Number.isFinite(opacity)) {
        prefs.esy_tile_opacity = Math.min(100, Math.max(0, Math.round(opacity)));
    }
    return prefs;
}

export function applyAppearance(root, prefs) {
    root.dataset.esyIconSize = prefs.esy_icon_size;
    root.dataset.esyTileSize = prefs.esy_tile_size;
    root.dataset.esyNameSize = prefs.esy_name_size;
    root.dataset.esySpacing = prefs.esy_spacing;
    // Phase B painting: the slider drives the tile box directly
    // (D4); background mode/colour/image and the icon-card settings
    // ride as body data attributes + CSS variables the adoption
    // layer in design_system.css keys off.
    root.dataset.esyLauncherBg = prefs.esy_launcher_bg_mode;
    root.dataset.esyTileShow = String(prefs.esy_tile_show);
    root.style.setProperty("--esy-tile-size", `${prefs.esy_icon_px}px`);
    root.style.setProperty("--esy-launcher-bg-color", prefs.esy_launcher_bg_color);
    if (prefs.esy_launcher_bg_image_set) {
        root.style.setProperty("--esy-launcher-bg-image", "url('/odoo_esy_brand/launcher_bg')");
    } else {
        root.style.removeProperty("--esy-launcher-bg-image");
    }
    if (prefs.esy_tile_color) {
        root.style.setProperty("--esy-ds-tile", prefs.esy_tile_color);
    } else {
        root.style.removeProperty("--esy-ds-tile");
    }
    root.style.setProperty("--esy-tile-opacity", String(prefs.esy_tile_opacity / 100));
    if (prefs.esy_launcher_columns > 0) {
        // The flag switches the launcher grid to its fixed-count
        // template, whose tracks share the content width exactly —
        // that is what guarantees no saved column count can ever
        // push the grid past the viewport (launcher overflow fix,
        // 2026-11-29; the template lives in mohammed_home_launcher).
        root.dataset.esyColsFixed = "true";
        root.style.setProperty("--esy-launcher-cols", String(prefs.esy_launcher_columns));
    } else {
        delete root.dataset.esyColsFixed;
        root.style.removeProperty("--esy-launcher-cols");
    }
}

export const esyAppearanceService = {
    dependencies: ["orm", "notification"],
    start(env, { orm, notification }) {
        const state = reactive(normalizeAppearance(session.odoo_esy_brand));
        applyAppearance(document.body, state);
        return {
            state,
            async ormWriteImage(base64) {
                await orm.write("res.users", [user.userId], { esy_launcher_bg_image: base64 });
                state.esy_launcher_bg_image_set = true;
            },
            async set(patch) {
                const next = normalizeAppearance({ ...state, ...patch });
                const changed = {};
                for (const key of Object.keys(ESY_APPEARANCE_DEFAULTS)) {
                    if (next[key] !== state[key]) {
                        changed[key] = next[key];
                    }
                }
                if (!Object.keys(changed).length) {
                    return;
                }
                applyAppearance(document.body, next);
                Object.assign(state, next);
                try {
                    const { esy_launcher_bg_image_set, ...writable } = changed;
                    await orm.write("res.users", [user.userId], writable);
                } catch {
                    // Never let the UI claim a save that did not happen:
                    // roll the paint back to the stored values.
                    const stored = normalizeAppearance(session.odoo_esy_brand);
                    applyAppearance(document.body, stored);
                    Object.assign(state, stored);
                    notification.add(
                        _t("Could not save your appearance settings. Your previous settings were restored."),
                        { type: "warning" }
                    );
                }
            },
        };
    },
};

registry.category("services").add("odoo_esy_brand", esyAppearanceService);

export class EsyAppearanceDialog extends Component {
    static template = "odoo_esy_brand.AppearanceDialog";
    static components = { Dialog };
    static props = { close: Function };

    setup() {
        this.appearance = useService("odoo_esy_brand");
        this.theme = useService("minimalism_theme");
        this.prefs = useState(this.appearance.state);
        this.themeState = useState(this.theme.state);
        this.title = _t("Appearance");
    }

    get isDark() {
        const mode = this.themeState.enabled ? this.themeState.mode : "auto";
        return (mode === "auto" ? this.theme.colorScheme : mode) === "dark";
    }

    // Both handlers are bound in the template by DIRECT reference
    // (t-on-change="setMode" / "setSize"), which OWL binds to this
    // component. An inline arrow in the template — (ev) => setSize('x',
    // ev) — receives the method UNBOUND, so `this` was undefined and
    // every size click threw "Cannot read properties of undefined
    // (reading 'appearance')" (live-proof finding, Enterprise-Look
    // v2). The field therefore travels on the input's name attribute,
    // which already matches the res.users field names.
    setMode(event) {
        this.theme.set({ mode: event.target.value });
    }

    setSize(event) {
        const field = event.target.name;
        if (Object.hasOwn(SELECTIONS, field)) {
            this.appearance.set({ [field]: event.target.value });
        }
    }

    setColumns(event) {
        const value = parseInt(event.target.value, 10);
        this.appearance.set({ esy_launcher_columns: Number.isNaN(value) ? 0 : value });
    }

    // Phase B handlers (bound by direct reference, like setSize).
    setIconPx(event) {
        this.appearance.set({ esy_icon_px: parseInt(event.target.value, 10) });
    }

    setBgMode(event) {
        this.appearance.set({ esy_launcher_bg_mode: event.target.value });
    }

    setBgColor(event) {
        this.appearance.set({ esy_launcher_bg_color: event.target.value });
    }

    setTileShow(event) {
        this.appearance.set({ esy_tile_show: event.target.checked });
    }

    setTileColor(event) {
        this.appearance.set({ esy_tile_color: event.target.value });
    }

    setTileOpacity(event) {
        this.appearance.set({ esy_tile_opacity: parseInt(event.target.value, 10) });
    }

    async setBgImage(event) {
        const file = event.target.files && event.target.files[0];
        if (!file) {
            return;
        }
        const dataUrl = await new Promise((resolve, reject) => {
            const reader = new FileReader();
            reader.onload = () => resolve(reader.result);
            reader.onerror = reject;
            reader.readAsDataURL(file);
        });
        const base64 = String(dataUrl).split(",")[1] || "";
        await this.appearance.set({ esy_launcher_bg_mode: "image" });
        try {
            const { user } = await import("@web/core/user");
            await this.appearance.ormWriteImage(base64);
        } catch {
            // set() already surfaces save failures for normal fields;
            // the image write failing leaves the previous background.
        }
        this.prefs.esy_launcher_bg_image_set = true;
        applyAppearance(document.body, normalizeAppearance(this.appearance.state));
    }
}

// The topbar systray button that used to open the dialog
// (EsyAppearanceButton, registry key "odoo_esy_brand.appearance",
// sequence 36) was removed in 19.0.6.0.3 on the owner's order: the
// entry point now lives in the user menu as «إعدادات المظهر» (see
// user_menu.js, which imports EsyAppearanceDialog from this file).
// The dialog, the service and the per-user fields are unchanged, so
// every saved preference keeps working exactly as before.
