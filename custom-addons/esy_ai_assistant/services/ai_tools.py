# -*- coding: utf-8 -*-
"""Read-only data tools for the ESY AI Assistant.

Every tool runs on the env it is given. The controller passes the
CURRENT user's env, never sudo, so Odoo access rights and record
rules are respected: a user only gets the data they are allowed to
see. Tools never create, modify or delete records.
"""
import logging
from datetime import datetime, time, timedelta

from dateutil.relativedelta import relativedelta

from odoo import fields

_logger = logging.getLogger(__name__)

MAX_LIMIT = 10


class EsyAiTools:
    """Data tools the Gemini model can call through function calling."""

    def __init__(self, env):
        self.env = env

    # -- helpers ------------------------------------------------------
    def _currency(self):
        return self.env.company.currency_id.name or ""

    def _period_bounds(self, period):
        """Return (start_date, end_date) for today / yesterday / week / month.

        yesterday = the full previous calendar day.
        week = last 7 days including today.
        month = current calendar month.
        end_date is exclusive.
        """
        today = fields.Date.today()
        if period == "yesterday":
            start = today - timedelta(days=1)
            end = today
        elif period == "week":
            start = today - timedelta(days=6)
            end = today + timedelta(days=1)
        elif period == "month":
            start = today.replace(day=1)
            end = start + relativedelta(months=1)
        else:  # today (default)
            start = today
            end = today + timedelta(days=1)
        return start, end

    def _period_label(self, period):
        return {
            "today": "today",
            "yesterday": "yesterday",
            "week": "last 7 days",
            "month": "this month",
        }.get(period, "today")

    @staticmethod
    def _clamp_limit(limit, default=5):
        try:
            limit = int(limit)
        except (TypeError, ValueError):
            limit = default
        return max(1, min(limit, MAX_LIMIT))

    # -- tools --------------------------------------------------------
    def sales_summary(self, period="today"):
        """Count + total of confirmed sale orders for a period."""
        period = period if period in ("today", "yesterday", "week", "month") else "today"
        start, end = self._period_bounds(period)
        start_dt = datetime.combine(start, time.min)
        end_dt = datetime.combine(end, time.min)
        groups = self.env["sale.order"].read_group(
            [
                ("state", "in", ("sale", "done")),
                ("date_order", ">=", fields.Datetime.to_string(start_dt)),
                ("date_order", "<", fields.Datetime.to_string(end_dt)),
                ("company_id", "=", self.env.company.id),
            ],
            ["amount_total"],
            [],
        )
        total = groups[0]["amount_total"] if groups else 0.0
        count = groups[0]["__count"] if groups else 0
        return {
            "period": self._period_label(period),
            "orders": count,
            "total": round(total or 0.0, 2),
            "currency": self._currency(),
        }

    def top_customers(self, limit=5):
        """Top customers by total confirmed sales."""
        limit = self._clamp_limit(limit, default=5)
        groups = self.env["sale.order"].read_group(
            [("state", "in", ("sale", "done"))],
            ["amount_total"],
            ["partner_id"],
            orderby="amount_total desc",
            limit=limit,
        )
        customers = []
        for group in groups:
            partner = group.get("partner_id")
            if not partner:
                continue
            customers.append(
                {
                    "name": partner[1],
                    "orders": group.get("partner_id_count", 0),
                    "total": round(group.get("amount_total") or 0.0, 2),
                }
            )
        return {"customers": customers, "currency": self._currency()}

    def stock_level(self, query=""):
        """On-hand / reserved / forecast qty for products by name or code."""
        query = (query or "").strip()
        if not query:
            return {"query": query, "products": []}
        products = self.env["product.product"].search(
            ["|", ("name", "ilike", query), ("default_code", "ilike", query)],
            limit=5,
        )
        found = []
        for product in products:
            on_hand = product.qty_available or 0.0
            forecast = product.virtual_available or 0.0
            reserved = max(0.0, on_hand - forecast)
            found.append(
                {
                    "name": product.display_name,
                    "code": product.default_code or "",
                    "on_hand": on_hand,
                    "reserved": reserved,
                    "forecast": forecast,
                    "uom": product.uom_id.name or "",
                }
            )
        return {"query": query, "products": found}

    def customer_info(self, query=""):
        """Customer details by name or phone, with invoiced totals."""
        query = (query or "").strip()
        if not query:
            return {"query": query, "customers": []}
        partners = self.env["res.partner"].search(
            ["|", ("name", "ilike", query), ("phone", "ilike", query)],
            limit=5,
        )
        currency = self._currency()
        found = []
        for partner in partners:
            invoices = self.env["account.move"].search(
                [
                    ("partner_id", "=", partner.id),
                    ("move_type", "=", "out_invoice"),
                    ("state", "=", "posted"),
                ]
            )
            total_invoiced = sum(invoices.mapped("amount_total"))
            unpaid = sum(
                invoices.filtered(lambda m: m.payment_state != "paid").mapped(
                    "amount_residual"
                )
            )
            found.append(
                {
                    "name": partner.display_name,
                    "phone": partner.phone or "",
                    "email": partner.email or "",
                    "total_invoiced": round(total_invoiced, 2),
                    "unpaid": round(unpaid, 2),
                    "currency": currency,
                }
            )
        return {"query": query, "customers": found}

    def invoices_summary(self, period="today"):
        """Count + total of posted customer invoices, plus unpaid total."""
        period = period if period in ("today", "yesterday", "week", "month") else "today"
        start, end = self._period_bounds(period)
        moves = self.env["account.move"].search(
            [
                ("move_type", "=", "out_invoice"),
                ("state", "=", "posted"),
                ("invoice_date", ">=", fields.Date.to_string(start)),
                ("invoice_date", "<", fields.Date.to_string(end)),
                ("company_id", "=", self.env.company.id),
            ]
        )
        total = sum(moves.mapped("amount_total"))
        unpaid = sum(
            moves.filtered(lambda m: m.payment_state != "paid").mapped(
                "amount_residual"
            )
        )
        return {
            "period": self._period_label(period),
            "invoices": len(moves),
            "total": round(total, 2),
            "unpaid": round(unpaid, 2),
            "currency": self._currency(),
        }

    def low_stock(self, limit=10):
        """Storable products with on-hand quantity below 5.

        Odoo 19 note: there is no 'product' (storable) value in
        product.template.type anymore — the type is 'consu' (Goods)
        and storability is the stored boolean ``is_storable``
        ('Track Inventory'). So the domain filters on is_storable.
        Note: qty_available is a non-stored computed field, so it
        cannot be used in the search ORDER BY; results are sorted
        in Python.
        """
        limit = self._clamp_limit(limit, default=10)
        products = self.env["product.product"].search(
            [("is_storable", "=", True), ("qty_available", "<", 5)],
            limit=limit,
        )
        found = [
            {
                "name": product.display_name,
                "code": product.default_code or "",
                "on_hand": product.qty_available or 0.0,
                "uom": product.uom_id.name or "",
            }
            for product in products
        ]
        found.sort(key=lambda item: item["on_hand"])
        return {"products": found}

    def journal_balances(self):
        """Current balance of every cash/bank journal of the company.

        A journal's balance is the balance of its liquidity (default)
        account: the sum of posted journal items on that account
        (account.move.line ``balance`` = debit - credit, in company
        currency) — the ledger itself, never a cached journal field.
        Journals without posted lines are reported at 0.0 so that
        e.g. the e-wallet journals always show up in a summary.
        """
        company = self.env.company
        journals = self.env["account.journal"].search(
            [("type", "in", ("bank", "cash")), ("company_id", "=", company.id)],
            order="sequence, id",
        )
        accounts = journals.mapped("default_account_id")
        balances = {}
        if accounts:
            groups = self.env["account.move.line"].read_group(
                [
                    ("account_id", "in", accounts.ids),
                    ("parent_state", "=", "posted"),
                    ("company_id", "=", company.id),
                ],
                ["balance"],
                ["account_id"],
            )
            balances = {
                group["account_id"][0]: group.get("balance") or 0.0
                for group in groups
                if group.get("account_id")
            }
        return {
            "journals": [
                {
                    "name": journal.name,
                    "type": journal.type,
                    "balance": round(
                        balances.get(journal.default_account_id.id, 0.0), 2
                    ),
                }
                for journal in journals
            ],
            "currency": self._currency(),
        }

    def top_debts(self, limit=5):
        """Customers with the largest unpaid receivable balances.

        Aggregates posted receivable journal items with a positive
        residual, grouped by partner — the same posted-lines source
        the debt book uses, so the figures are the ledger's own.
        ``total`` is the full outstanding receivable across ALL
        partners, not just the listed ones.
        """
        limit = self._clamp_limit(limit, default=5)
        domain = [
            ("account_id.account_type", "=", "asset_receivable"),
            ("parent_state", "=", "posted"),
            ("amount_residual", ">", 0),
            ("company_id", "=", self.env.company.id),
        ]
        groups = self.env["account.move.line"].read_group(
            domain,
            ["amount_residual"],
            ["partner_id"],
            orderby="amount_residual desc",
            limit=limit,
        )
        debts = []
        for group in groups:
            partner = group.get("partner_id")
            if not partner:
                continue
            debts.append(
                {
                    "name": partner[1],
                    "amount": round(group.get("amount_residual") or 0.0, 2),
                }
            )
        totals = self.env["account.move.line"].read_group(
            domain, ["amount_residual"], []
        )
        total = totals[0]["amount_residual"] if totals else 0.0
        return {
            "debts": debts,
            "total": round(total or 0.0, 2),
            "currency": self._currency(),
        }

    # -- dispatcher ---------------------------------------------------
    def execute(self, name, args):
        """Execute one tool call by name. Always returns a JSON-able dict."""
        args = dict(args or {})
        try:
            if name == "sales_summary":
                return self.sales_summary(args.get("period") or "today")
            if name == "top_customers":
                return self.top_customers(args.get("limit") or 5)
            if name == "stock_level":
                return self.stock_level(args.get("query") or "")
            if name == "customer_info":
                return self.customer_info(args.get("query") or "")
            if name == "invoices_summary":
                return self.invoices_summary(args.get("period") or "today")
            if name == "low_stock":
                return self.low_stock(args.get("limit") or 10)
            if name == "journal_balances":
                return self.journal_balances()
            if name == "top_debts":
                return self.top_debts(args.get("limit") or 5)
            return {"error": "Unknown tool: %s" % name}
        except Exception as exc:  # noqa: BLE001 - tool errors must not crash the chat
            _logger.exception("ESY AI Assistant: tool %s failed", name)
            return {"error": "Tool %s failed: %s" % (name, exc)}
