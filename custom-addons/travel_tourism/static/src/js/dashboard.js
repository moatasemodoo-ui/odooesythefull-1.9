/** @odoo-module **/

import { Component, onWillStart, useState } from "@odoo/owl";
import { useService } from "@web/core/utils/hooks";
import { registry } from "@web/core/registry";

export class TravelDashboard extends Component {
    static template = "travel_tourism.Dashboard";

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.state = useState({ bookings: 0, active: 0, visas: 0, dueVisas: 0, packages: 0, duePassports: 0, upcoming: [] });
        onWillStart(async () => {
            const today = new Date().toISOString().slice(0, 10);
            const results = await Promise.all([
                this.orm.searchCount("travel.booking", []),
                this.orm.searchCount("travel.booking", [["state", "not in", ["completed", "cancelled"]]]),
                this.orm.searchCount("travel.visa.application", []),
                this.orm.call("travel.visa.application", "dashboard_expiring_count", []),
                this.orm.searchCount("travel.tour.package", [["state", "=", "published"], ["active", "=", true]]),
                this.orm.call("travel.booking.traveler", "dashboard_expiring_count", []),
                this.orm.searchRead("travel.booking", [["departure_date", ">=", today], ["state", "not in", ["completed", "cancelled"]]], ["name", "partner_id", "destination_id", "departure_date", "state"], { limit: 6, order: "departure_date asc" }),
            ]);
            [this.state.bookings, this.state.active, this.state.visas, this.state.dueVisas, this.state.packages, this.state.duePassports, this.state.upcoming] = results;
        });
    }

    open(model, name, domain = []) {
        return this.action.doAction({ type: "ir.actions.act_window", name, res_model: model, views: [[false, "list"], [false, "form"]], domain, target: "current" });
    }
    openBookings() { return this.open("travel.booking", "Bookings"); }
    openVisas() { return this.open("travel.visa.application", "Visa Applications"); }
    openTravelers() { return this.open("travel.booking.traveler", "Passport Expiry Review"); }
    openPackages() { return this.open("travel.tour.package", "Tour Packages"); }
    openReports() { return this.action.doAction("travel_tourism.action_travel_booking_report"); }
}

registry.category("actions").add("travel_tourism.dashboard", TravelDashboard);
