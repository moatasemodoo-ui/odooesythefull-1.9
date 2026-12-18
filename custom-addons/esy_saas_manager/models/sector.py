# -*- coding: utf-8 -*-
"""Sector add-on catalogue: the per-tenant extras layer.

Packages (esy.saas.package) are the cumulative tiers every tenant on a
tier shares. Sectors are different in kind: optional, activity-specific
add-ons (a carpentry workshop, a poultry farm, a supermarket…) that the
provider activates for ONE tenant on top of whatever package that
tenant runs. They are deliberately NOT part of any package — the
catalogue is data, seeded here, and a hard constraint keeps the two
layers disjoint so package diffs can never install or remove a sector
module by accident.

Activation itself lives on the tenant (esy.saas.tenant): the provider
ticks sectors on the tenant record, and they reach the tenant database
through the same XML-RPC machinery as package changes (provisioning
CLI for new tenants, button_immediate_install for existing ones). The
tenant-side record of the allowed set is the ``esy_saas.sectors``
config parameter, written by both paths and read back on every sync.
"""
import logging

from odoo import _, api, fields, models
from odoo.exceptions import ValidationError

_logger = logging.getLogger(__name__)


class EsySaasSector(models.Model):
    _name = "esy.saas.sector"
    _description = "OdooESY SaaS Sector Add-on"
    _order = "sequence, id"

    name = fields.Char(required=True, translate=True)
    module_name = fields.Char(
        string="Module", required=True,
        help="Technical name of the add-on installed in the tenant "
             "database when this sector is activated.")
    sequence = fields.Integer(default=10)
    description = fields.Text(translate=True)
    active = fields.Boolean(default=True)
    tenant_count = fields.Integer(
        compute="_compute_tenant_count", string="Tenants")

    _module_unique = models.Constraint(
        "UNIQUE(module_name)", "A module can appear only once in the "
        "sector catalogue.")

    def _compute_tenant_count(self):
        counts = self.env["esy.saas.tenant"]._read_group(
            [("sector_ids", "in", self.ids)], ["sector_ids"],
            ["__count"])
        by_sector = {}
        for sector, count in counts:
            by_sector[sector.id] = by_sector.get(sector.id, 0) + count
        for sector in self:
            sector.tenant_count = by_sector.get(sector.id, 0)

    @api.constrains("module_name")
    def _check_not_a_package_module(self):
        """The two layers stay disjoint: a module that belongs to any
        package can never enter the sector catalogue (package upgrades
        and downgrades would otherwise fight sector activation).
        Archived packages count too — archiving must not open an
        overlap window."""
        universe = set()
        packages = self.env["esy.saas.package"].with_context(
            active_test=False).search([])
        for package in packages:
            universe.update(package.get_module_list())
        for sector in self:
            if sector.module_name in universe:
                raise ValidationError(_(
                    "Module %(m)s already belongs to a package — it "
                    "cannot also be a sector add-on.",
                    m=sector.module_name))

    @api.model
    def sector_universe(self):
        """Technical names of every module in the catalogue."""
        return self.search([]).mapped("module_name")

    @api.model
    def module_dependency_closure(self, module_names):
        """Transitive dependency closure of ``module_names`` according
        to the module graph visible in THIS (control) database —
        including the named modules themselves. Used to protect sector
        dependencies (e.g. esy_payroll → mohammed_hr) from package
        downgrades."""
        Module = self.env["ir.module.module"]
        seen = set()
        stack = list(module_names or [])
        while stack:
            name = stack.pop()
            if name in seen:
                continue
            seen.add(name)
            module = Module.search([("name", "=", name)], limit=1)
            if module:
                stack.extend(
                    dep.name for dep in module.dependencies_id
                    if dep.name not in seen)
            else:
                # The closure is only as good as this database's
                # addons path: a missing record silently weakens the
                # downgrade guard, so make it loud in the log.
                _logger.warning(
                    "esy_saas_manager: no ir.module.module record for "
                    "%r in the control database — its dependency "
                    "closure is incomplete (is the add-on on the "
                    "control instance's addons path?)", name)
        return seen
