# -*- coding: utf-8 -*-
"""Executive KPI dashboard.

A transient record holds one snapshot for the current company. Every
KPI block is guarded by a registry check (``'sale.order' in self.env``)
so the addon never requires the apps it reports on: install it next to
any subset of the suite and the missing blocks simply read zero /
"not installed" instead of crashing.
"""
from datetime import datetime, time, timedelta

from odoo import api, fields, models


class EsyDashboard(models.TransientModel):
    _name = "esy.dashboard"
    _description = "ESY Executive Dashboard"

    name = fields.Char(default="ESY Executive Dashboard")
    company_id = fields.Many2one(
        "res.company",
        string="Company",
        default=lambda self: self.env.company,
        required=True,
    )
    currency_id = fields.Many2one(
        "res.currency", related="company_id.currency_id", readonly=True
    )
    refreshed_at = fields.Datetime(string="Last Refresh", readonly=True)

    # Sales
    has_sales = fields.Boolean(readonly=True)
    sales_today = fields.Monetary(readonly=True, currency_field="currency_id")
    sales_month = fields.Monetary(readonly=True, currency_field="currency_id")
    sales_orders_today = fields.Integer(string="Orders Today", readonly=True)

    # Finance
    has_finance = fields.Boolean(readonly=True)
    cash_bank_balance = fields.Monetary(
        string="Cash & Bank", readonly=True, currency_field="currency_id"
    )
    receivables_overdue = fields.Monetary(
        string="Overdue Receivables", readonly=True, currency_field="currency_id"
    )
    payables_overdue = fields.Monetary(
        string="Overdue Payables", readonly=True, currency_field="currency_id"
    )
    invoices_overdue_count = fields.Integer(
        string="Overdue Invoices", readonly=True
    )

    # Inventory
    has_stock = fields.Boolean(readonly=True)
    stock_value = fields.Monetary(
        string="Stock Value", readonly=True, currency_field="currency_id"
    )

    # CRM
    has_crm = fields.Boolean(readonly=True)
    crm_open_value = fields.Monetary(
        string="Open Pipeline", readonly=True, currency_field="currency_id"
    )
    crm_open_count = fields.Integer(string="Open Opportunities", readonly=True)

    # WhatsApp
    has_whatsapp = fields.Boolean(readonly=True)
    whatsapp_today = fields.Integer(string="Conversations Today", readonly=True)
    whatsapp_unassigned = fields.Integer(string="Unassigned Queue", readonly=True)

    # HR
    has_hr = fields.Boolean(readonly=True)
    hr_employees = fields.Integer(string="Employees", readonly=True)
    hr_present = fields.Integer(string="Present Now", readonly=True)

    # ------------------------------------------------------------------
    @api.model
    def default_get(self, fields_list):
        values = super().default_get(fields_list)
        snapshot = self._collect_kpis(self.env.company)
        for key, value in snapshot.items():
            if key in fields_list or not fields_list:
                values[key] = value
        return values

    @api.model
    def action_open_dashboard(self):
        """Entry point used by the app menu (via a server action):
        materialise one dashboard record so the board opens as a saved
        record with a proper display name, not an unsaved NewId form."""
        record = self.create({})
        return {
            "type": "ir.actions.act_window",
            "name": "Dashboard",
            "res_model": self._name,
            "res_id": record.id,
            "view_mode": "form",
            "views": [(self.env.ref("esy_dashboard.view_esy_dashboard_form").id, "form")],
            "target": "current",
        }

    def action_refresh(self):
        self.ensure_one()
        self.write(self._collect_kpis(self.company_id))
        return {
            "type": "ir.actions.act_window",
            "name": "Dashboard",
            "res_model": self._name,
            "res_id": self.id,
            "view_mode": "form",
            "target": "current",
        }

    # ------------------------------------------------------------------
    # KPI collection — one guarded block per source app.
    # ------------------------------------------------------------------
    @api.model
    def _collect_kpis(self, company):
        now = fields.Datetime.now()
        today_start = datetime.combine(now.date(), time.min)
        month_start = today_start.replace(day=1)
        values = {"refreshed_at": now}

        if "sale.order" in self.env:
            orders = self.env["sale.order"]
            domain = [
                ("company_id", "=", company.id),
                ("state", "in", ["sale", "done"]),
            ]
            today = orders.search(domain + [("date_order", ">=", today_start)])
            month = orders.search(domain + [("date_order", ">=", month_start)])
            values.update(
                has_sales=True,
                sales_today=sum(today.mapped("amount_total")),
                sales_month=sum(month.mapped("amount_total")),
                sales_orders_today=len(today),
            )

        if "account.move.line" in self.env:
            lines = self.env["account.move.line"]
            base = [
                ("company_id", "=", company.id),
                ("parent_state", "=", "posted"),
            ]
            cash = lines.search(
                base + [("account_id.account_type", "=", "asset_cash")]
            )
            values["cash_bank_balance"] = sum(cash.mapped("balance"))
            today = fields.Date.context_today(self)
            overdue_receivable = lines.search(
                base
                + [
                    ("account_id.account_type", "=", "asset_receivable"),
                    ("amount_residual", ">", 0),
                    ("date_maturity", "<", today),
                ]
            )
            overdue_payable = lines.search(
                base
                + [
                    ("account_id.account_type", "=", "liability_payable"),
                    ("amount_residual", "<", 0),
                    ("date_maturity", "<", today),
                ]
            )
            values.update(
                has_finance=True,
                receivables_overdue=sum(
                    overdue_receivable.mapped("amount_residual")
                ),
                payables_overdue=-sum(
                    overdue_payable.mapped("amount_residual")
                ),
                invoices_overdue_count=len(
                    overdue_receivable.mapped("move_id")
                    | overdue_payable.mapped("move_id")
                ),
            )

        if "stock.quant" in self.env:
            quants = self.env["stock.quant"].search(
                [
                    ("company_id", "=", company.id),
                    ("location_id.usage", "=", "internal"),
                    ("quantity", ">", 0),
                ]
            )
            if "value" in self.env["stock.quant"]._fields:
                total = sum(quants.mapped("value"))
            else:
                total = sum(
                    quant.quantity * quant.product_id.standard_price
                    for quant in quants
                )
            values.update(has_stock=True, stock_value=total)

        if "crm.lead" in self.env:
            leads = self.env["crm.lead"].search(
                [
                    ("company_id", "in", [company.id, False]),
                    ("type", "=", "opportunity"),
                    ("active", "=", True),
                    ("probability", "<", 100),
                ]
            )
            values.update(
                has_crm=True,
                crm_open_value=sum(leads.mapped("expected_revenue")),
                crm_open_count=len(leads),
            )

        if "flousflow.whatsapp.conversation" in self.env:
            conversations = self.env["flousflow.whatsapp.conversation"]
            values.update(
                has_whatsapp=True,
                whatsapp_today=conversations.search_count(
                    [
                        ("company_id", "=", company.id),
                        ("create_date", ">=", today_start),
                    ]
                ),
                whatsapp_unassigned=conversations.search_count(
                    [
                        ("company_id", "=", company.id),
                        ("state", "=", "unassigned"),
                    ]
                ),
            )

        if "hr.employee" in self.env:
            employees = self.env["hr.employee"].search(
                [("company_id", "=", company.id), ("active", "=", True)]
            )
            present = 0
            if "hr.attendance" in self.env:
                open_attendances = self.env["hr.attendance"].search(
                    [
                        # hr.attendance has no company_id field in Odoo 19
                        # core; the company is reached through the employee.
                        ("employee_id.company_id", "=", company.id),
                        ("check_out", "=", False),
                        ("check_in", ">=", today_start - timedelta(days=1)),
                    ]
                )
                present = len(open_attendances.mapped("employee_id"))
            values.update(
                has_hr=True, hr_employees=len(employees), hr_present=present
            )

        return values
