# SPDX-License-Identifier: LGPL-3.0-or-later
"""White label (owner order 2026-11-30, brand 19.0.5.10.0): the Apps
page must never talk to Odoo's app store.

Core's base_import_module merges apps.odoo.com results into Apps
searches/reads whenever the client asks with module_type
'industries' (ir.module.module.web_read / the search path around it
both funnel into _get_modules_from_apps, which POSTs to
https://apps.odoo.com/loempia/listdatamodules). This override keeps
the exact same signature and return shape but answers from the LOCAL
module registry only — the store is never contacted, and industry
searches simply list what exists on this system.
"""

from odoo import api, models


class IrModuleModule(models.Model):
    _inherit = "ir.module.module"

    @api.model
    def _get_modules_from_apps(
        self, fields, module_type, module_name, domain=None, limit=None, offset=None
    ):
        if "name" not in fields:
            fields = fields + ["name"]
        domain = list(domain or [])
        if module_name:
            domain = domain + [("name", "=", module_name)]
        records = self.search(domain, limit=limit, offset=offset)
        return records.read(fields)
