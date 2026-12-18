# -*- coding: utf-8 -*-
from odoo import fields, models


class EsyHelpdeskStage(models.Model):
    _name = "esy.helpdesk.stage"
    _description = "Helpdesk Stage"
    _order = "sequence, id"

    name = fields.Char(required=True, translate=True)
    sequence = fields.Integer(default=10)
    is_in_progress = fields.Boolean(
        string="In Progress",
        help="Tickets in this stage count as being worked on.",
    )
    is_done = fields.Boolean(
        string="Closing Stage",
        help="Moving a ticket into a closing stage stamps its closing "
        "time and triggers the CSAT rating request.",
    )
    fold = fields.Boolean(string="Folded in Kanban")

    _name_unique = models.Constraint(
        "unique(name)", "A helpdesk stage with this name already exists."
    )
