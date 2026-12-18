/** @odoo-module **/
import { Component, onWillStart, useState } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";

export class ConstructionDashboard extends Component {
    static template = "construction_real_estate.Dashboard";
    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        // The dashboard template invokes this handler through arrow wrappers
        // (t-on-click="() => open('...')"), which OWL dispatches as a bare
        // function call: `this` would be undefined and `this.action` throws
        // "Cannot read properties of undefined (reading 'action')".
        // Bind it so every call site keeps the component as `this`.
        this.open = this.open.bind(this);
        this.state = useState({ loading: true, counts: {}, error: false });
        onWillStart(() => this.loadCounts());
    }
    async loadCounts() {
        const queries = {
            projects: ["construction.project", []],
            activeProjects: ["construction.project", [["stage", "=", "construction"]]],
            availableUnits: ["real.estate.unit", [["state", "=", "available"]]],
            activeContracts: ["real.estate.contract", [["state", "in", ["confirmed", "invoiced"]]]],
            pendingMaintenance: ["property.maintenance.request", [["state", "in", ["new", "in_progress", "waiting"]]]],
            activeGuarantees: ["construction.guarantee.letter", [["state", "=", "active"]]],
            draftGuarantees: ["construction.guarantee.letter", [["state", "=", "draft"]]],
        };
        try {
            const values = await Promise.all(Object.values(queries).map(([model, domain]) => this.orm.searchCount(model, domain)));
            this.state.counts = Object.fromEntries(Object.keys(queries).map((key, index) => [key, values[index]]));
        } catch {
            this.state.error = true;
        } finally {
            this.state.loading = false;
        }
    }
    open(xmlId) { return this.action.doAction(xmlId); }
    refresh() { this.state.loading = true; return this.loadCounts(); }
}
registry.category("actions").add("construction_real_estate.dashboard", ConstructionDashboard);
