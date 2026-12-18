# -*- coding: utf-8 -*-
"""Panel integration: billing state on the tenant record itself.

Everything here is a read model over esy.saas.subscription — the
tenant form shows the tenant's billing health at a glance (current
period, last invoice and whether it is paid, next due) without
leaving the panel workflow the provider already uses.
"""
from odoo import api, fields, models


class EsySaasOperation(models.Model):
    _inherit = "esy.saas.operation"

    type = fields.Selection(
        selection_add=[("billing", "Billing")],
        ondelete={"billing": "set default"})


class EsySaasTenant(models.Model):
    _inherit = "esy.saas.tenant"

    subscription_ids = fields.One2many(
        "esy.saas.subscription", "tenant_id", string="Subscriptions")
    billing_state = fields.Selection(
        [("none", "No subscription"),
         ("draft", "Draft"),
         ("active", "Active"),
         ("overdue", "Overdue"),
         ("escalated", "Escalated"),
         ("cancelled", "Cancelled")],
        string="Billing", compute="_compute_billing_summary")
    billing_summary = fields.Text(
        string="Billing summary", compute="_compute_billing_summary")

    def _live_subscription(self):
        self.ensure_one()
        live = self.subscription_ids.filtered(
            lambda s: s.state != "cancelled")
        return live[:1] if live else self.env[
            "esy.saas.subscription"]

    @api.depends("subscription_ids.state",
                 "subscription_ids.current_period_label",
                 "subscription_ids.last_invoice_id",
                 "subscription_ids.last_invoice_state",
                 "subscription_ids.next_due_date",
                 "subscription_ids.paid_through")
    def _compute_billing_summary(self):
        for tenant in self:
            sub = tenant._live_subscription()
            if not sub:
                tenant.billing_state = (
                    "cancelled" if tenant.subscription_ids
                    else "none")
                tenant.billing_summary = (
                    "No live subscription. Create one from the "
                    "Billing tab to start period invoicing."
                    if tenant.subscription_ids else
                    "No subscription. Create one from the Billing "
                    "tab to start period invoicing.")
                continue
            tenant.billing_state = sub.state
            last = "—"
            if sub.last_invoice_id:
                last = "%s (%s)" % (
                    sub.last_invoice_id.name or sub.last_invoice_id.id,
                    sub.last_invoice_state)
            tenant.billing_summary = (
                "Subscription: %(sub)s\n"
                "Current period: %(period)s\n"
                "Last invoice: %(last)s\n"
                "Paid through: %(paid)s\n"
                "Next due: %(due)s"
            ) % {
                "sub": sub.name,
                "period": sub.current_period_label or "—",
                "last": last,
                "paid": sub.paid_through or "—",
                "due": sub.next_due_date or "—",
            }

    def action_open_billing(self):
        """Open the tenant's live subscription, or the creation
        form pre-filled for this tenant."""
        self.ensure_one()
        action = {
            "type": "ir.actions.act_window",
            "name": "Subscription",
            "res_model": "esy.saas.subscription",
            "view_mode": "form",
            "target": "current",
            "context": {
                "default_tenant_id": self.id,
                "default_package_id": self.package_id.id or False,
            },
        }
        sub = self._live_subscription()
        if sub:
            action["res_id"] = sub.id
        return action
