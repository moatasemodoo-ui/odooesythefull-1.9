from odoo import fields, models

class ResCompany(models.Model):
    _inherit = "res.company"

    mhr_loan_account_id = fields.Many2one("account.account", string="حساب سلف الموظفين")
    mhr_salary_expense_account_id = fields.Many2one("account.account", string="حساب مصروف الرواتب")
    mhr_salary_payable_account_id = fields.Many2one("account.account", string="حساب رواتب مستحقة")
    mhr_penalty_account_id = fields.Many2one("account.account", string="حساب إيراد/تسوية الجزاءات")
    mhr_reward_account_id = fields.Many2one("account.account", string="حساب مصروف المكافآت")
    mhr_payroll_journal_id = fields.Many2one("account.journal", string="دفتر يومية الرواتب", domain="[('type', 'in', ('bank', 'cash', 'general'))]")
