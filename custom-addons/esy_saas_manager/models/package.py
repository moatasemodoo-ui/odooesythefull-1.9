# -*- coding: utf-8 -*-
from odoo import _, api, fields, models
from odoo.exceptions import ValidationError


class EsySaasPackage(models.Model):
    _name = "esy.saas.package"
    _description = "OdooESY SaaS Package"
    _order = "sequence, id"

    name = fields.Char(required=True, translate=True)
    code = fields.Char(
        required=True,
        help="Technical code written into the tenant as esy_saas.plan.",
    )
    sequence = fields.Integer(default=10)
    module_names = fields.Text(
        string="Modules",
        help="Comma- or newline-separated technical module names that "
             "make up this package (cumulative: include lower tiers).",
    )
    # Owner-facing app picker (2026-12-11): choose apps from a list
    # instead of typing technical names into module_names — hand-typed
    # names broke the Basic package in production ('brand' instead of
    # 'odoo_esy_brand', two names merged without a comma). module_names
    # stays the storage provisioning reads; this field is its safe editor.
    module_ids = fields.Many2many(
        "ir.module.module",
        string="Apps in this package",
        compute="_compute_module_ids",
        inverse="_inverse_module_ids",
        domain=[
            ("state", "=", "installed"),
            ("author", "not in",
             ["Odoo S.A.", "Odoo", "odoo", "", False]),
            ("name", "not in",
             ["esy_saas_manager", "esy_saas_agent", "esy_saas_billing"]),
        ],
        help="Pick the apps included in this package. Sector apps are "
             "activated per tenant and cannot join a package.",
    )
    module_count = fields.Integer(
        compute="_compute_module_count", string="Apps")
    max_users = fields.Integer(
        string="Max internal users",
        default=0,
        help="0 = unlimited. Enforced inside the tenant by "
             "esy_saas_agent.",
    )
    description = fields.Text(translate=True)
    active = fields.Boolean(default=True)
    tenant_count = fields.Integer(
        compute="_compute_tenant_count", string="Tenants")

    _code_unique = models.Constraint(
        "UNIQUE(code)", "Package codes must be unique.")

    def _compute_tenant_count(self):
        counts = self.env["esy.saas.tenant"]._read_group(
            [("package_id", "in", self.ids)], ["package_id"],
            ["__count"])
        by_package = {pkg.id: count for pkg, count in counts}
        for package in self:
            package.tenant_count = by_package.get(package.id, 0)

    @api.depends("module_names")
    def _compute_module_ids(self):
        Module = self.env["ir.module.module"].sudo()
        for package in self:
            names = package.get_module_list()
            package.module_ids = Module.search(
                [("name", "in", names)]) if names else Module.browse()

    def _inverse_module_ids(self):
        for package in self:
            package.module_names = ",".join(
                package.module_ids.mapped("name"))

    @api.depends("module_names")
    def _compute_module_count(self):
        for package in self:
            package.module_count = len(package.get_module_list())

    def copy(self, default=None):
        # code is UNIQUE: a duplicated package needs its own code so the
        # owner can start from an existing package and adjust it.
        self.ensure_one()
        default = dict(default or {})
        if "code" not in default:
            base = f"{self.code}-copy"
            code, suffix = base, 2
            while self.search_count([("code", "=", code)]):
                code = f"{base}{suffix}"
                suffix += 1
            default["code"] = code
        if "name" not in default:
            default["name"] = _("%(name)s (copy)", name=self.name)
        return super().copy(default)

    @api.constrains("module_names")
    def _check_not_a_sector_module(self):
        """Mirror of the sector-side disjointness constraint: a
        package may never absorb a sector catalogue module, or
        package diffs would start installing/removing per-tenant
        sector activations."""
        catalogue = set(self.env["esy.saas.sector"].sector_universe())
        if not catalogue:
            return
        for package in self:
            overlap = catalogue & set(package.get_module_list())
            if overlap:
                raise ValidationError(_(
                    "Module(s) %(m)s belong to the sector catalogue — "
                    "they are activated per tenant and cannot join a "
                    "package.", m=", ".join(sorted(overlap))))

    def get_module_list(self):
        """Ordered, de-duplicated technical names of this package."""
        self.ensure_one()
        names = []
        for chunk in (self.module_names or "").replace("\n", ",").split(","):
            name = chunk.strip()
            if name and name not in names:
                names.append(name)
        return names

    @api.model
    def compute_diff(self, current_modules, target_modules,
                     universe=None):
        """Pure package-diff: what to install / remove to move a tenant
        from ``current_modules`` to ``target_modules``.

        ``universe`` (the union of every package's modules) bounds
        ``to_remove``: a tenant's installed snapshot contains core and
        dependency modules (account, mail, ...) that belong to no
        package — those must NEVER become uninstall candidates. (Found
        by the Stage-4 live proof: an upgrade's op log listed core
        modules as pending removals.)"""
        current = list(dict.fromkeys(current_modules or []))
        target = list(dict.fromkeys(target_modules or []))
        to_remove = [m for m in current if m not in target]
        if universe is not None:
            allowed = set(universe)
            to_remove = [m for m in to_remove if m in allowed]
        return {
            "to_install": [m for m in target if m not in current],
            "to_remove": to_remove,
        }

    def package_universe(self):
        """Union of the module lists of every known package."""
        universe = []
        for package in self.search([]):
            universe += package.get_module_list()
        return list(dict.fromkeys(universe))
