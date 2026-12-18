/** @odoo-module **/
// SPDX-License-Identifier: LGPL-3.0-or-later
//
// Odoo.Esy Global Search — "type anywhere" search (owner spec
// 2026-11-28: «اخفي لي صندوق البحث وخليه عندما يكتب حرف يطلع مع
// الاقتراحات»).
//
// Design, exactly as the owner specified:
//   * NO new search box is built. Odoo's own command palette
//     (Ctrl+K, @web/core/commands) is EXTENDED with one extra
//     provider in the default namespace.
//   * The provider adds, next to the palette's built-in commands:
//       - apps and menu items matched by their (Arabic) display
//         names — the same data the core "/" namespace provider
//         uses, surfaced here so everything lands in ONE list;
//       - records, FIVE per type, via name_search under the
//         CURRENT USER's rights (never sudo): customers
//         (res.partner), sales orders (sale.order), products
//         (product.template), customer invoices (account.move
//         restricted to out_invoice). Enter/click opens the
//         record's form view. A model that is missing or not
//         readable by the user is skipped silently.
//     The palette itself caps the merged list at 100 entries,
//     fuzzy-sorts it, and drops stale provider answers
//     (KeepLast), so fast typing never shows outdated results.
//   * A tiny service listens for keydown at the window (capture
//     phase): a single printable character typed while NOT
//     editing anything and with NO dialog open opens the palette
//     with that character as the initial query. Modifier combos,
//     function/navigation keys, IME composition, and typing
//     inside any input/textarea/select/contenteditable (form
//     fields, view search bars, the chatter composer, settings)
//     never trigger it. Ctrl+K keeps working untouched.
//   * The app launcher's own search pill is hidden by CSS (see
//     design_system.css, APP LAUNCHER section): filtering apps
//     now happens through this palette. Per-view search bars
//     (o_searchview) are functional filters and are NOT touched.

import { Component } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { fuzzyLookup } from "@web/core/utils/search";
import { computeAppsAndMenuItems } from "@web/webclient/menus/menu_helpers";
import { DefaultCommandItem } from "@web/core/commands/command_palette";

// ---------------------------------------------------------------------------
// Command item components (the palette renders one per result)
// ---------------------------------------------------------------------------

/** App result: the app's original icon + name, like the core "/" provider. */
export class EsyAppCommandItem extends Component {
    static template = "odoo_esy_brand.EsyAppCommandItem";
    static props = {
        webIconData: { type: String, optional: true },
        webIcon: { type: Object, optional: true },
        ...DefaultCommandItem.props,
    };
}

/** Record result: the record name + a small pill naming its type. */
export class EsyRecordCommandItem extends Component {
    static template = "odoo_esy_brand.EsyRecordCommandItem";
    static props = {
        esyLabel: { type: String, optional: true },
        ...DefaultCommandItem.props,
    };
}

// ---------------------------------------------------------------------------
// Categories (labels show if the palette ever renders grouped results;
// while a query is typed the palette renders one flat fuzzy-sorted list)
// ---------------------------------------------------------------------------

const commandCategoryRegistry = registry.category("command_categories");
commandCategoryRegistry
    .add("esy_customers", { name: _t("Customers") }, { sequence: 60 })
    .add("esy_sales_orders", { name: _t("Sales Orders") }, { sequence: 61 })
    .add("esy_products", { name: _t("Products") }, { sequence: 62 })
    .add("esy_invoices", { name: _t("Invoices") }, { sequence: 63 });

// ---------------------------------------------------------------------------
// Record models searched (five results each, owner-stated scope)
// ---------------------------------------------------------------------------

const RECORD_MODELS = [
    { model: "res.partner", category: "esy_customers", label: _t("Customers") },
    {
        model: "sale.order",
        category: "esy_sales_orders",
        label: _t("Sales Orders"),
        // sale.order only searches its reference by default; this
        // core context key extends name_search to the partner name,
        // so typing a customer letter surfaces their orders too.
        context: { sale_show_partner_name: true },
    },
    { model: "product.template", category: "esy_products", label: _t("Products") },
    {
        model: "account.move",
        category: "esy_invoices",
        label: _t("Invoices"),
        // Customer invoices only; account.move's name_search already
        // matches the number, the reference and the partner name.
        domain: [["move_type", "=", "out_invoice"]],
        // The invoice's display name is just its number, which does
        // NOT contain the partner name that name_search matched on —
        // and the palette re-filters every result by its name, so
        // without the partner suffix the invoice would be dropped.
        partnerSuffix: true,
    },
];
const RECORD_LIMIT = 5;
const APP_LIMIT = 8;
const MENU_LIMIT = 12;

async function searchRecords(env, query) {
    const orm = env.services.orm;
    const action = env.services.action;
    if (!orm || !action) {
        return [];
    }
    const perModel = await Promise.all(
        RECORD_MODELS.map(async (cfg) => {
            try {
                const kwargs = {
                    name: query,
                    domain: cfg.domain || [],
                    operator: "ilike",
                    limit: RECORD_LIMIT,
                };
                if (cfg.context) {
                    kwargs.context = cfg.context;
                }
                const found = await orm.call(cfg.model, "name_search", [], kwargs);
                let names = Object.fromEntries(found || []);
                if (cfg.partnerSuffix && found && found.length) {
                    try {
                        const rows = await orm.read(
                            cfg.model,
                            found.map(([resId]) => resId),
                            ["partner_id"]
                        );
                        for (const row of rows) {
                            if (row.partner_id && row.partner_id[1]) {
                                names[row.id] = `${names[row.id]} — ${row.partner_id[1]}`;
                            }
                        }
                    } catch {
                        // Keep the plain display names if the read fails.
                    }
                }
                return (found || []).map(([resId]) => ({
                    Component: EsyRecordCommandItem,
                    category: cfg.category,
                    name: names[resId],
                    props: { esyLabel: cfg.label },
                    // The palette treats a truthy return value of
                    // action() as a NEW palette config, so the action
                    // must resolve to undefined: await doAction inside
                    // a block body and return nothing (core pattern).
                    action: async () => {
                        await action.doAction({
                            type: "ir.actions.act_window",
                            res_model: cfg.model,
                            res_id: resId,
                            views: [[false, "form"]],
                        });
                    },
                }));
            } catch {
                // Model not installed or not readable by this user:
                // skip it silently, exactly as specified.
                return [];
            }
        })
    );
    return perModel.flat();
}

function searchMenus(env, query) {
    const menuService = env.services.menu;
    if (!menuService) {
        return [];
    }
    const commands = [];
    let apps = [];
    let menuItems = [];
    try {
        ({ apps, menuItems } = computeAppsAndMenuItems(menuService.getMenuAsTree("root")));
    } catch {
        return [];
    }
    for (const menu of fuzzyLookup(query, apps, (m) => m.label).slice(0, APP_LIMIT)) {
        const props = {};
        if (menu.webIconData) {
            const prefix = menu.webIconData.startsWith("P")
                ? "data:image/svg+xml;base64,"
                : "data:image/png;base64,";
            props.webIconData = menu.webIconData.startsWith("data:image")
                ? menu.webIconData
                : prefix + menu.webIconData.replace(/\s/g, "");
        } else {
            props.webIcon = menu.webIcon;
        }
        commands.push({
            Component: EsyAppCommandItem,
            category: "apps",
            name: menu.label,
            href: menu.href || `#menu_id=${menu.id}&action_id=${menu.actionID}`,
            props,
            action: async () => {
                await menuService.selectMenu(menu);
            },
        });
    }
    const matchedMenus = fuzzyLookup(query, menuItems, (m) =>
        (m.parents + " / " + m.label).split("/").reverse().join("/")
    ).slice(0, MENU_LIMIT);
    for (const menu of matchedMenus) {
        commands.push({
            category: "menu_items",
            name: menu.parents + " / " + menu.label,
            href: menu.href || `#menu_id=${menu.id}&action_id=${menu.actionID}`,
            action: async () => {
                await menuService.selectMenu(menu);
            },
        });
    }
    return commands;
}

const commandProviderRegistry = registry.category("command_provider");
commandProviderRegistry.add("esy_global_search", {
    async provide(env, options = {}) {
        const query = (options.searchValue || "").trim();
        if (!query) {
            return [];
        }
        const menus = searchMenus(env, query);
        const records = await searchRecords(env, query);
        return [...menus, ...records];
    },
});

// ---------------------------------------------------------------------------
// Type-anywhere: one printable character opens the palette with it
// ---------------------------------------------------------------------------

export const esyTypeAnywhereService = {
    dependencies: ["command"],
    start(env, { command }) {
        let lastOpenAt = 0;
        const onKeyDown = (ev) => {
            // Never hijack shortcuts, IME composition or repeats of
            // the very keystroke that opened the palette.
            if (ev.isComposing || ev.ctrlKey || ev.metaKey || ev.altKey) {
                return;
            }
            // Single printable characters only: this excludes Enter,
            // Escape, arrows, Backspace and every function key. The
            // space bar is excluded on purpose: on a plain page it
            // scrolls, and a one-space query is meaningless.
            if (typeof ev.key !== "string" || ev.key.length !== 1 || ev.key === " ") {
                return;
            }
            // The user is editing something: form fields, view
            // search bars, the chatter composer, settings inputs...
            const target = ev.target;
            if (
                target &&
                target.closest &&
                target.closest("input, textarea, select, [contenteditable]")
            ) {
                return;
            }
            // A dialog (including the palette itself) is open.
            if (document.querySelector(".o_dialog, .o_command_palette")) {
                return;
            }
            const now = Date.now();
            if (now - lastOpenAt < 400) {
                return;
            }
            lastOpenAt = now;
            ev.preventDefault();
            ev.stopPropagation();
            command.openMainPalette({ searchValue: ev.key });
        };
        window.addEventListener("keydown", onKeyDown, { capture: true });
    },
};

registry.category("services").add("esy_type_anywhere", esyTypeAnywhereService);
