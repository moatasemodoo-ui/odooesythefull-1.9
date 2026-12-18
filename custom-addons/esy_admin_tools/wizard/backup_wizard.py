# -*- coding: utf-8 -*-
""" "Backup Now" wizard: shows/persists the backup configuration and
runs an immediate backup of the current database."""
from odoo import api, fields, models, _
from odoo.exceptions import UserError


class EsyBackupWizard(models.TransientModel):
    _name = "esy.backup.wizard"
    _description = "ESY Backup Now"

    backup_dir = fields.Char(
        string="Backup Directory",
        help="Directory on the server where backup files are stored.",
    )
    retention = fields.Integer(
        string="Backups to Keep",
        help="Older successful backups of this database are deleted.",
    )

    @api.model
    def default_get(self, fields_list):
        values = super().default_get(fields_list)
        backup_model = self.env["esy.backup"]
        if "backup_dir" in fields_list:
            values["backup_dir"] = backup_model._backup_dir()
        if "retention" in fields_list:
            values["retention"] = backup_model._retention()
        return values

    def action_run_backup(self):
        self.ensure_one()
        params = self.env["ir.config_parameter"].sudo()
        if self.backup_dir:
            params.set_param("esy_admin_tools.backup_dir", self.backup_dir)
        if self.retention:
            params.set_param(
                "esy_admin_tools.backup_retention", str(self.retention)
            )
        record = self.env["esy.backup"].action_backup_now(origin="manual")
        if record.state != "done":
            raise UserError(
                _("The backup failed: %s", record.log or _("unknown error"))
            )
        return {
            "type": "ir.actions.act_window",
            "name": _("Database Backup"),
            "res_model": "esy.backup",
            "res_id": record.id,
            "view_mode": "form",
            "target": "current",
        }
