/** @odoo-module **/

import { Component, onWillStart, useState } from "@odoo/owl";
import { useService } from "@web/core/utils/hooks";
import { registry } from "@web/core/registry";

export class InternationalProcurementDashboard extends Component {
    static template = "international_procurement.Dashboard";

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.state = useState({ deals: 0, inProgress: 0, activeLcs: 0, expiringGuarantees: 0, shipments: 0, recent: [] });
        onWillStart(async () => {
            const today = new Date().toISOString().slice(0, 10);
            const result = await Promise.all([
                this.orm.searchCount("international.purchase.deal", []),
                this.orm.searchCount("international.purchase.deal", [["state", "not in", ["closed", "cancelled"]]]),
                this.orm.searchCount("international.purchase.lc", [["state", "in", ["open", "amended"]]]),
                this.orm.call("international.purchase.guarantee", "dashboard_expiring_count", []),
                this.orm.searchCount("international.purchase.shipment", [["state", "in", ["departed", "customs", "arrived"]]]),
                this.orm.searchRead("international.purchase.deal", [["state", "not in", ["closed", "cancelled"]]], ["name", "title", "vendor_id", "expected_delivery_date", "state"], { limit: 6, order: "request_date desc" }),
            ]);
            [this.state.deals, this.state.inProgress, this.state.activeLcs, this.state.expiringGuarantees, this.state.shipments, this.state.recent] = result;
        });
    }

    open(model, name, domain = []) {
        return this.action.doAction({ type: "ir.actions.act_window", name, res_model: model, views: [[false, "list"], [false, "form"]], domain, target: "current" });
    }
    openDeals() { return this.action.doAction("international_procurement.action_international_deal"); }
    openLcs() { return this.open("international.purchase.lc", "Letters of Credit"); }
    openGuarantees() { return this.open("international.purchase.guarantee", "Bank Guarantees"); }
    openShipments() { return this.open("international.purchase.shipment", "Shipments and Customs"); }
    openReports() { return this.action.doAction("international_procurement.action_international_deal_reports"); }
}

registry.category("actions").add("international_procurement.dashboard", InternationalProcurementDashboard);
