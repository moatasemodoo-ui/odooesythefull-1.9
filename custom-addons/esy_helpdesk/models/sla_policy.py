# -*- coding: utf-8 -*-
from odoo import fields, models


class EsyHelpdeskSlaPolicy(models.Model):
    _name = "esy.helpdesk.sla.policy"
    _description = "Helpdesk SLA Policy"
    _order = "name, id"
    _check_company_auto = True

    name = fields.Char(required=True)
    company_id = fields.Many2one(
        "res.company",
        help="Leave empty for a policy shared by all companies.",
        ondelete="cascade",
    )
    line_ids = fields.One2many(
        "esy.helpdesk.sla.policy.line", "policy_id", string="Targets"
    )
    active = fields.Boolean(default=True)

    _name_company_unique = models.Constraint(
        "unique(name, company_id)",
        "An SLA policy with this name already exists for the company.",
    )

    def line_for_priority(self, priority):
        self.ensure_one()
        return self.line_ids.filtered(lambda line: line.priority == priority)[:1]


class EsyHelpdeskSlaPolicyLine(models.Model):
    _name = "esy.helpdesk.sla.policy.line"
    _description = "Helpdesk SLA Policy Target"
    _order = "priority desc, id"

    policy_id = fields.Many2one(
        "esy.helpdesk.sla.policy", required=True, ondelete="cascade"
    )
    priority = fields.Selection(
        [
            ("0", "Normal"),
            ("1", "Important"),
            ("2", "Urgent"),
            ("3", "Critical"),
        ],
        required=True,
        default="0",
    )
    first_response_hours = fields.Float(
        string="First Response (hours)",
        help="Target time for the first agent reply. 0 disables the target.",
    )
    resolution_hours = fields.Float(
        string="Resolution (hours)",
        help="Target time to close the ticket. 0 disables the target.",
    )

    _priority_policy_unique = models.Constraint(
        "unique(policy_id, priority)",
        "Each priority can only have one target line per SLA policy.",
    )
