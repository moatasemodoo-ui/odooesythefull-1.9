# -*- coding: utf-8 -*-
from odoo.tests.common import TransactionCase


class TestAuditLog(TransactionCase):
    @classmethod
    def _relax_orphan_not_null_columns(cls):
        """Same accommodation as flousflow_whatsapp's test common:
        in a restricted-registry run (``-u esy_admin_tools``), columns
        of not-yet-loaded modules (e.g. account's ``autopost_bills``
        on res_partner) stay NOT NULL in the database while absent
        from the loaded model, so partner creation would fail for
        reasons unrelated to this suite."""
        cls.env.cr.execute(
            """
            SELECT column_name FROM information_schema.columns
             WHERE table_name = 'res_partner'
               AND is_nullable = 'NO'
               AND column_default IS NULL
            """
        )
        known = set(cls.env["res.partner"]._fields)
        for (column,) in cls.env.cr.fetchall():
            if column not in known:
                cls.env.cr.execute(
                    'ALTER TABLE res_partner ALTER COLUMN "%s" DROP NOT NULL'
                    % column
                )

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._relax_orphan_not_null_columns()
        cls.Log = cls.env["esy.audit.log"]
        partner_model = cls.env["ir.model"].search(
            [("model", "=", "res.partner")], limit=1
        )
        name_field = cls.env["ir.model.fields"].search(
            [("model", "=", "res.partner"), ("name", "=", "name")], limit=1
        )
        cls.rule = cls.env["esy.audit.rule"].create(
            {
                "name": "Partner audit (test)",
                "model_id": partner_model.id,
                "field_ids": [(6, 0, [name_field.id])],
                "track_create": True,
                "track_write": True,
                "track_unlink": True,
            }
        )

    def _logs_for(self, partner, action):
        return self.Log.search(
            [
                ("model_name", "=", "res.partner"),
                ("res_id", "=", partner.id),
                ("action", "=", action),
            ]
        )

    def test_create_write_unlink_are_logged(self):
        partner = self.env["res.partner"].create({"name": "Audited Partner"})
        create_logs = self._logs_for(partner, "create")
        self.assertTrue(create_logs, "creation of a ruled model must be logged")
        self.assertEqual(create_logs[0].user_id, self.env.user)
        self.assertIn("Audited Partner", create_logs[0].changes)

        partner.write({"name": "Audited Partner Renamed"})
        write_logs = self._logs_for(partner, "write")
        self.assertTrue(write_logs, "a tracked field change must be logged")
        summary = write_logs[0].changes
        self.assertIn("name", summary)
        self.assertIn("Audited Partner", summary)
        self.assertIn("Audited Partner Renamed", summary)

        partner_id = partner.id
        partner.unlink()
        unlink_logs = self.Log.search(
            [
                ("model_name", "=", "res.partner"),
                ("res_id", "=", partner_id),
                ("action", "=", "unlink"),
            ]
        )
        self.assertTrue(unlink_logs, "deletion of a ruled model must be logged")
        self.assertEqual(unlink_logs[0].res_name, "Audited Partner Renamed")

    def test_untracked_field_change_is_not_logged(self):
        partner = self.env["res.partner"].create({"name": "Field Filter Partner"})
        self.Log.search(
            [
                ("model_name", "=", "res.partner"),
                ("res_id", "=", partner.id),
            ]
        ).unlink()
        # 'comment' is not in the rule's field list: no write entry.
        partner.write({"comment": "internal note"})
        self.assertFalse(self._logs_for(partner, "write"))

    def test_unruled_model_is_not_logged(self):
        country = self.env["res.country"].search([], limit=1)
        country.write({"name": country.name})
        logs = self.Log.search(
            [("model_name", "=", "res.country"), ("res_id", "=", country.id)]
        )
        self.assertFalse(logs)
