# -*- coding: utf-8 -*-
from odoo import fields, models


class EsySaasOperation(models.Model):
    _name = "esy.saas.operation"
    _description = "OdooESY SaaS Operation Log"
    _order = "create_date desc, id desc"

    tenant_id = fields.Many2one(
        "esy.saas.tenant", required=True, ondelete="cascade")
    type = fields.Selection([
        ("provision", "Provision"),
        ("sync", "Sync"),
        ("renew", "Renew"),
        ("suspend", "Suspend"),
        ("reactivate", "Reactivate"),
        ("convert", "Convert trial"),
        ("upgrade", "Package upgrade"),
        ("downgrade", "Package downgrade"),
        ("sector", "Sector activation"),
        ("sector_remove", "Sector removal"),
        ("note", "Note"),
    ], required=True, default="note")
    summary = fields.Text()
    state = fields.Selection(
        [("done", "Done"), ("failed", "Failed")],
        default="done", required=True)
    user_id = fields.Many2one(
        "res.users", string="By", default=lambda self: self.env.user,
        readonly=True)
