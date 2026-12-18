/** @odoo-module **/

import { Component, onWillStart, useState } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { _t } from "@web/core/l10n/translation";

export class FlousflowEnterpriseReports extends Component {
    static template = "flousflow_accounting.FlousflowEnterpriseReports";

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.notification = useService("notification");

        // The template invokes these through arrow wrappers
        // (t-on-click="() => openMove(line)"), which OWL dispatches as
        // bare calls — `this` would be undefined inside them. Bind them
        // here (same fix as the construction dashboard's open()).
        this.openMove = this.openMove.bind(this);
        this.openEntries = this.openEntries.bind(this);

        this.state = useState({
            loading: false,
            reportId: false,
            reportType: "profit_loss",
            dateFrom: "",
            dateTo: "",
            comparisonMode: "none",
            targetMove: "posted",
            displayMode: "expanded",
            lines: [],
        });

        onWillStart(() => this.loadDefaults());
    }

    async loadDefaults() {
        try {
            const defaults = await this.orm.call(
                "flousflow.account.report",
                "default_get",
                [[
                    "company_id", "date_from", "date_to",
                    "report_type", "comparison_mode",
                    "display_mode", "target_move"
                ]]
            );

            const now = new Date();
            const yearStart = new Date(now.getFullYear(), 0, 1);
            const fmt = d =>
                `${d.getFullYear()}-${String(d.getMonth()+1).padStart(2,"0")}-${String(d.getDate()).padStart(2,"0")}`;

            this.state.companyId = Array.isArray(defaults.company_id) ? defaults.company_id[0] : defaults.company_id;
            this.state.dateFrom = defaults.date_from || fmt(yearStart);
            this.state.dateTo = defaults.date_to || fmt(now);
            this.state.reportType = defaults.report_type || "profit_loss";
            this.state.comparisonMode = defaults.comparison_mode || "none";
            this.state.targetMove = defaults.target_move || "posted";
            this.state.displayMode = defaults.display_mode || "expanded";

            await this.generate();
        } catch (error) {
            this.notifyError(error);
        }
    }

    async generate() {
        if (!this.state.dateFrom || !this.state.dateTo) {
            this.notification.add(_t("Select the start and end dates."), {
                type: "warning"
            });
            return;
        }

        this.state.loading = true;
        try {
            const values = {
                company_id: this.state.companyId,
                date_from: this.state.dateFrom,
                date_to: this.state.dateTo,
                date_filter: "custom",
                report_type: this.state.reportType,
                comparison_mode: this.state.comparisonMode,
                target_move: this.state.targetMove,
                display_mode: this.state.displayMode,
            };

            if (this.state.reportId) {
                await this.orm.write(
                    "flousflow.account.report",
                    [Number(this.state.reportId)],
                    values
                );
            } else {
                const createdIds = await this.orm.create(
                    "flousflow.account.report",
                    [values]
                );
                this.state.reportId = createdIds[0];
            }

            await this.orm.call(
                "flousflow.account.report",
                "action_generate",
                [[Number(this.state.reportId)]]
            );

            this.state.lines = await this.orm.searchRead(
                "flousflow.account.report.line",
                [["report_id", "=", Number(this.state.reportId)]],
                [
                    "name", "code", "date", "move_name",
                    "debit", "credit", "balance",
                    "opening_balance", "closing_balance",
                    "comparison_balance", "variance",
                    "bucket_current", "bucket_1_30",
                    "bucket_31_60", "bucket_61_90",
                    "bucket_90_plus", "level",
                    "is_total", "is_section", "move_id"
                ],
                { order: "sequence, id" }
            );

        } catch (error) {
            this.notifyError(error);
        } finally {
            this.state.loading = false;
        }
    }

    notifyError(error) {
        console.error(error);
        this.notification.add(
            error?.data?.message || error?.message || _t("An error occurred."),
            { type: "danger" }
        );
    }

    // Button titles via _t() (not literals in the template) so they
    // are translatable; the template binds them with t-att-title.
    openMoveTitle() {
        return _t("Open Journal Entry");
    }

    openEntriesTitle() {
        return _t("Open Journal Items");
    }

    formatAmount(value) {
        return new Intl.NumberFormat("en-US", {
            minimumFractionDigits: 2,
            maximumFractionDigits: 2
        }).format(Number(value || 0));
    }

    async openMove(line) {
        if (!line.move_id) return;
        try {
            const result = await this.orm.call(
                "flousflow.account.report.line",
                "action_open_move",
                [[line.id]]
            );
            await this.action.doAction(result);
        } catch (error) {
            this.notifyError(error);
        }
    }

    async openEntries(line) {
        try {
            const result = await this.orm.call(
                "flousflow.account.report.line",
                "action_open_entries",
                [[line.id]]
            );
            await this.action.doAction(result);
        } catch (error) {
            this.notifyError(error);
        }
    }

    async runAction(method) {
        if (!this.state.reportId) return;
        try {
            const result = await this.orm.call(
                "flousflow.account.report",
                method,
                [[Number(this.state.reportId)]]
            );
            if (result) await this.action.doAction(result);
        } catch (error) {
            this.notifyError(error);
        }
    }

    printReport() {
        return this.runAction("action_print");
    }

    exportExcel() {
        return this.runAction("action_export_xlsx");
    }
}

registry.category("actions").add(
    "flousflow_accounting.enterprise_reports",
    FlousflowEnterpriseReports
);


