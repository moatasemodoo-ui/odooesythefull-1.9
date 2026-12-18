/** @odoo-module **/

import { Component, onMounted, onWillStart, onWillUnmount, useState } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";

// Launcher tile order (owner decision 2026-11-28): the grid mirrors
// the app order of his Odoo Enterprise reference (fitcsa launcher)
// for the apps that exist in both systems — Discuss, Accounting,
// Calendar, To-do, Contacts, CRM, Sales, Dashboards, Point of Sale,
// Documents, Project, Purchase, Inventory, Employees, Time Off,
// Expenses, WhatsApp, Link Tracker, Apps, Settings.  His extra apps
// (not in the reference) keep their visibility and follow after the
// mirrored block, grouped by family.  Apps whose menu xmlid is not
// listed here keep their relative menu order at the very end
// (Array.prototype.sort is stable), so a future addon can never
// break or hide a tile — ordering is by menu XMLID only, and no app
// is added or removed by this list.
const LAUNCHER_APP_ORDER = [
    // --- mirrored from the Enterprise reference ---
    "mail.menu_root_discuss", // Discuss
    "account.menu_finance", // Accounting
    "calendar.mail_menu_calendar", // Calendar (also the reference's Appointments slot)
    "project_todo.menu_todo_todos", // To-do
    "contacts.menu_contacts", // Contacts
    "crm.crm_menu_root", // CRM
    "sale.sale_menu_root", // Sales
    "spreadsheet_dashboard.spreadsheet_dashboard_menu_root", // Dashboards
    "point_of_sale.menu_point_root", // Point of Sale
    "esy_documents.menu_esy_documents_root", // Documents
    "project.menu_main_pm", // Project
    "purchase.menu_purchase_root", // Purchase
    "stock.menu_stock_root", // Inventory
    "hr.menu_hr_root", // Employees
    "hr_holidays.menu_hr_holidays_root", // Time Off
    "hr_expense.menu_hr_expense_root", // Expenses
    "flousflow_whatsapp.menu_whatsapp_root", // WhatsApp (main)
    "utm.menu_link_tracker_root", // Link Tracker
    "base.menu_management", // Apps
    "base.menu_administration", // Settings
    // --- OdooESY extras, after the mirrored block ---
    "esy_dashboard.menu_esy_dashboard_root", // Executive dashboard
    "mohammed_home_launcher.menu_mohammed_home_launcher", // App Centre itself
    "mrp.menu_mrp_root", // Manufacturing
    "carpentry_workshop.menu_carpentry_root", // Carpentry
    "construction_real_estate.menu_construction_root", // Construction & Real Estate
    "travel_tourism.menu_travel_root", // Travel & Tourism
    "international_procurement.menu_international_procurement_root", // International Procurement
    "mohammed_hr.menu_mhr_root", // Mohammed HR
    "hr_attendance.menu_hr_attendance_root", // Attendances
    "esy_approvals.menu_esy_approvals_root", // Approvals
    "esy_helpdesk.menu_helpdesk_root", // Helpdesk
    "whatsapp_connector.menu_whatsapp_root", // WhatsApp Business
    "mohammed_whatsapp_community.menu_mwc_root", // WhatsApp Community
    "mohammed_whatsapp_enterprise.menu_mohammed_whatsapp_root", // Mohammed WhatsApp
    "telegram_bot_m2o.menu_telegram_bot_root", // Telegram
    "esy_admin_tools.menu_esy_admin_tools_root", // Admin Tools
    "esy_saas_manager.menu_saas_root", // SaaS Manager
    "base.menu_tests", // Tests (debug only)
];

const LAUNCHER_ORDER_INDEX = new Map(
    LAUNCHER_APP_ORDER.map((xmlid, index) => [xmlid, index])
);

function sortLauncherApps(apps) {
    return apps.slice().sort((a, b) => {
        const ia = LAUNCHER_ORDER_INDEX.has(a.xmlid)
            ? LAUNCHER_ORDER_INDEX.get(a.xmlid)
            : Number.MAX_SAFE_INTEGER;
        const ib = LAUNCHER_ORDER_INDEX.has(b.xmlid)
            ? LAUNCHER_ORDER_INDEX.get(b.xmlid)
            : Number.MAX_SAFE_INTEGER;
        return ia - ib;
    });
}

export class MohammedHomeLauncher extends Component {
    static template = "mohammed_home_launcher.MohammedHomeLauncher";

    setup() {
        this.openApp = (app) => this._openApp(app);
        this.menuService = useService("menu");

        this.state = useState({
            apps: [],
            search: "",
            loading: true,
        });

        onWillStart(() => {
            // Owner order 2026-12-11: hide the App Centre's own tile
            // (مركز التطبيقات) inside the launcher — it only reopens
            // this same screen.
            this.state.apps = sortLauncherApps(
                this.menuService.getApps().filter(
                    (app) => app.xmlid !== "mohammed_home_launcher.menu_mohammed_home_launcher"
                )
            );
            this.state.loading = false;
        });

        /* Launcher cleanup (owner order 2026-11-29): while THIS
           action is on screen, <body> carries .esy-on-launcher and
           the brand layer (odoo_esy_brand design_system.css) blends
           the topbar into the launcher — same flat background, no
           separating border, app-menu sections hidden; the systray
           (company, activities, messages, settings, user menu) is
           untouched. The class is removed on unmount, so inside any
           app the topbar returns to its full normal behaviour. */
        onMounted(() => {
            document.body.classList.add("esy-on-launcher");
        });
        onWillUnmount(() => {
            document.body.classList.remove("esy-on-launcher");
        });
    }

    get filteredApps() {
        const search = this.state.search.trim().toLowerCase();

        if (!search) {
            return this.state.apps;
        }

        return this.state.apps.filter((app) =>
            (app.name || "").toLowerCase().includes(search)
        );
    }

    async _openApp(app) {
        const findActionMenu = (menu) => {
            if (!menu) {
                return null;
            }

            if (menu.actionID) {
                return menu;
            }

            for (const childId of menu.children || []) {
                const child = this.menuService.getMenu(childId);
                const result = findActionMenu(child);

                if (result) {
                    return result;
                }
            }

            return null;
        };

        const target = findActionMenu(app);

        if (target) {
            await this.menuService.selectMenu(target);
        } else {
            console.warn("No accessible action found for app:", app.name);
        }
    }
}

registry.category("actions").add(
    "mohammed_home_launcher",
    MohammedHomeLauncher
);

