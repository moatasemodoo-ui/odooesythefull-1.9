from odoo import models, _
from odoo.exceptions import UserError


class AccountMove(models.Model):
    _inherit = "account.move"

    def action_create_flousflow_obligation(self):
        self.ensure_one()
        if self.state != "posted":
            raise UserError(_("يجب ترحيل قيد اليومية أولاً قبل ربطه بالتزام."))
        expense_lines = self.line_ids.filtered(
            lambda l: l.account_id.account_type in ("expense", "expense_direct_cost")
        )
        if not expense_lines:
            raise UserError(_("لم يتم العثور على سطر حساب مصروف في هذا القيد."))
        line = expense_lines[0]
        payable_lines = self.line_ids.filtered(
            lambda l: l.account_id.account_type in ("liability_payable", "liability_current")
            and not l.reconciled
        )
        obligation = self.env["flousflow.smart.obligation"].create({
            "name": _("التزام: %s") % (line.account_id.display_name),
            "company_id": self.company_id.id,
            "partner_id": self.partner_id.id,
            "expense_account_id": line.account_id.id,
            "move_id": self.id,
            "payable_line_id": payable_lines[:1].id,
            "amount": abs(line.balance),
            "currency_id": self.currency_id.id or self.company_id.currency_id.id,
            "due_date": self.invoice_date or self.date,
        })
        return {
            "type": "ir.actions.act_window",
            "name": _("التزام جديد"),
            "res_model": "flousflow.smart.obligation",
            "view_mode": "form",
            "res_id": obligation.id,
            "target": "current",
        }
