/** @odoo-module **/
import { Component, onWillStart, useState } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";

export class MhrDashboard extends Component {
    static template = "mohammed_hr.Dashboard";
    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.state = useState({loading: true, employees: 0, activeLoans: 0, loanBalance: 0,
            draftPayslips: 0, confirmedPayslips: 0, paidPayslips: 0, netPayroll: 0,
            rewards: 0, penalties: 0, pendingAdjustments: 0});
        onWillStart(() => this.loadData());
    }
    async loadData() {
        const [employees, loans, slips, adjustments] = await Promise.all([
            this.orm.searchRead("hr.employee", [["active", "=", true]], ["id"], {limit: 5000}),
            this.orm.searchRead("mhr.loan", [["state", "=", "disbursed"]], ["balance"], {limit: 5000}),
            this.orm.searchRead("mhr.payslip", [], ["state", "net_amount"], {limit: 5000}),
            this.orm.searchRead("mhr.adjustment", [], ["kind", "amount", "deduction_amount", "state"], {limit: 5000}),
        ]);
        this.state.employees = employees.length;
        this.state.activeLoans = loans.length;
        this.state.loanBalance = loans.reduce((s, r) => s + (r.balance || 0), 0);
        this.state.draftPayslips = slips.filter(r => r.state === "draft").length;
        this.state.confirmedPayslips = slips.filter(r => r.state === "confirmed").length;
        this.state.paidPayslips = slips.filter(r => r.state === "paid").length;
        this.state.netPayroll = slips.filter(r => r.state !== "cancel").reduce((s, r) => s + (r.net_amount || 0), 0);
        this.state.rewards = adjustments.filter(r => r.kind === "reward" && r.state !== "cancel").reduce((s,r)=>s+(r.amount||0),0);
        this.state.penalties = adjustments.filter(r => ["penalty", "absence", "late"].includes(r.kind) && r.state !== "cancel").reduce((s,r)=>s+(r.amount||r.deduction_amount||0),0);
        this.state.pendingAdjustments = adjustments.filter(r => r.state === "draft").length;
        this.state.loading = false;
    }
    open(model, name, domain = []) {
        return this.action.doAction({type: "ir.actions.act_window", name, res_model: model, views: [[false,"list"],[false,"form"]], domain, target: "current"});
    }
    openEmployees() { return this.open("hr.employee", "الموظفون"); }
    openLoans() { return this.open("mhr.loan", "السلف"); }
    openSlips() { return this.open("mhr.payslip", "كشوف الرواتب"); }
    openBatches() { return this.open("mhr.payroll.batch", "مسيرات الرواتب"); }
    openAdjustments() { return this.open("mhr.adjustment", "المكافآت والجزاءات"); }
    openPending() { return this.open("mhr.payslip", "الرواتب المعتمدة غير المسلّمة", [["state","=","confirmed"]]); }
    money(value) { return new Intl.NumberFormat("ar", {maximumFractionDigits: 2}).format(value || 0); }
}
registry.category("actions").add("mohammed_hr.dashboard", MhrDashboard);
