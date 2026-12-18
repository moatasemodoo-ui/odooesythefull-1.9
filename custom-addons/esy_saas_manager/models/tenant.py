# -*- coding: utf-8 -*-
"""One record per tenant database + remote control over XML-RPC.

The manager talks to the tenant's own Odoo XML-RPC endpoint, using the
provider account (``esy-admin``) that provisioning created inside that
tenant. The tenant URL is built from the subdomain
(``<scheme>://<subdomain>.<base-domain>[:port]``) so the Host header —
and therefore the SaaS ``dbfilter`` — selects exactly this tenant's
database, in production (wildcard DNS) and in local proofs
(/etc/hosts entries) alike.
"""
import logging
import os
import re
import secrets
import subprocess
import sys
import xmlrpc.client
from datetime import timedelta

from odoo import _, api, fields, models
from odoo.exceptions import UserError
from odoo.tools import config

_logger = logging.getLogger(__name__)

STATES = [
    ("draft", "Draft"),
    ("trial", "Trial"),
    ("active", "Active"),
    ("suspended", "Suspended"),
    ("expired", "Expired"),
]


def _pid_running(pid):
    """True only if the process exists AND is not a zombie (defunct).

    A detached provisioning child is never reaped by the web worker,
    so after it exits it lingers as a zombie; os.kill(pid, 0) alone
    would wrongly report it as still running and block a retry.
    """
    if not pid:
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False
    try:
        with open("/proc/%d/stat" % pid, "rb") as fh:
            # state is the token right after the comm in parentheses
            state = fh.read().rsplit(b")", 1)[1].split()[0]
            return state != b"Z"
    except OSError:
        return True  # cannot tell — assume alive (safe side)


class EsySaasTenant(models.Model):
    _name = "esy.saas.tenant"
    _description = "OdooESY SaaS Tenant"
    _inherit = ["mail.thread"]
    _order = "expiry_date, name"

    name = fields.Char(string="Client", required=True, tracking=True)
    subdomain = fields.Char(
        required=True, tracking=True,
        help="First DNS label: <subdomain>.<base domain>. The tenant "
             "database is named exactly like it.")
    db_name = fields.Char(
        string="Database", compute="_compute_db_name", store=True,
        readonly=False,
        help="Defaults to the subdomain; override only if the database "
             "was created under a different name.")
    package_id = fields.Many2one(
        "esy.saas.package", string="Package", tracking=True,
        ondelete="restrict")
    sector_ids = fields.Many2many(
        "esy.saas.sector", "esy_saas_tenant_sector_rel",
        "tenant_id", "sector_id", string="Sector add-ons",
        tracking=True,
        help="Optional activity add-ons activated for THIS tenant on "
             "top of its package. Ticking a sector only records the "
             "intent: new tenants receive them at provisioning, "
             "existing tenants via 'Apply sectors'. Activation is "
             "one-way — unticking never uninstalls (see the removal "
             "confirmation in the danger zone).")
    sectors_synced = fields.Char(
        string="Sectors (in tenant)", readonly=True,
        help="The esy_saas.sectors parameter read back from the "
             "tenant database at the last sync: the tenant-side "
             "record of its allowed sector set.")
    sector_failed = fields.Text(
        string="Last sector failure", readonly=True,
        help="Details of the most recent failed sector activation on "
             "this tenant. Non-empty means the tenant is only "
             "PARTIALLY activated and needs attention; a fully "
             "successful 'Apply sectors' clears it.")
    sector_summary = fields.Char(
        string="Sectors", compute="_compute_sector_status")
    sector_pending = fields.Boolean(
        string="Sectors pending", compute="_compute_sector_status",
        help="A ticked sector is not (yet) installed in the tenant "
             "according to the last sync.")
    sector_status = fields.Text(
        string="Sector status", compute="_compute_sector_status")
    state = fields.Selection(
        STATES, default="draft", required=True, tracking=True)
    start_as = fields.Selection(
        [("trial", "Trial (14 days, full package)"),
         ("active", "Active (paid)")],
        default="trial",
        help="How provisioning should start this tenant.")
    start_date = fields.Date(default=fields.Date.context_today)
    expiry_date = fields.Date(tracking=True)
    grace_days = fields.Integer(default=7)
    days_remaining = fields.Integer(
        compute="_compute_days_remaining", string="Days left")
    expiring_soon = fields.Boolean(
        compute="_compute_days_remaining", string="Expiring soon")
    admin_login = fields.Char(
        string="Client admin login", default="admin")
    admin_email = fields.Char(string="Client admin email")
    provider_login = fields.Char(default="esy-admin")
    provider_password = fields.Char(
        string="Provider password (in tenant)",
        groups="esy_saas_manager.group_saas_admin",
        help="Password of the provider account inside THIS tenant. "
             "Generated by provisioning, printed once, stored only "
             "here and in the operator's tenants/<tenant>.env file.")
    state_before_suspend = fields.Char(readonly=True)
    renew_days = fields.Integer(
        default=30, help="Days added by the Renew action.")
    confirm_downgrade = fields.Boolean(
        string="I understand downgrade UNINSTALLS modules and deletes "
               "their data in the tenant")
    confirm_sector_removal = fields.Boolean(
        string="I understand removing a sector UNINSTALLS its module "
               "and deletes its data in the tenant")
    user_count = fields.Integer(
        string="Users (synced)", readonly=True)
    installed_modules = fields.Text(
        string="Installed modules (synced)", readonly=True)
    last_sync = fields.Datetime(readonly=True)
    notes = fields.Text()
    operation_ids = fields.One2many(
        "esy.saas.operation", "tenant_id", string="Operations")
    provision_command = fields.Text(
        compute="_compute_provision_command", string="Provisioning command",
        help="Run on the SaaS host (operator only). Creates the "
             "database, loads Arabic first, installs the package + "
             "the agent, creates both admin accounts and prints a "
             "JSON summary including the provider password (once).")
    provisioning_started = fields.Datetime(
        string="Provisioning started", readonly=True,
        help="When the panel Provision button last started a "
             "background provisioning run for this tenant.")
    provisioning_pid = fields.Integer(
        string="Provisioning process", readonly=True,
        help="PID of the background provisioning process started by "
             "the panel button (0 = none / finished).")

    _subdomain_unique = models.Constraint(
        "UNIQUE(subdomain)", "Subdomains must be unique.")

    # ------------------------------------------------------------------
    @api.depends("subdomain")
    def _compute_db_name(self):
        for tenant in self:
            if not tenant.db_name:
                tenant.db_name = tenant.subdomain

    @api.depends("expiry_date", "state")
    def _compute_days_remaining(self):
        today = fields.Date.context_today(self)
        for tenant in self:
            if tenant.expiry_date:
                tenant.days_remaining = (tenant.expiry_date - today).days
            else:
                tenant.days_remaining = 0
            tenant.expiring_soon = bool(
                tenant.state in ("trial", "active")
                and tenant.expiry_date
                and 0 <= tenant.days_remaining <= 7)

    @api.depends("sector_ids", "installed_modules", "sector_failed")
    def _compute_sector_status(self):
        # The catalogue is fetched ONCE for the whole recordset (this
        # compute backs the tenant list view — no per-row searches).
        catalogue = self.env["esy.saas.sector"].search([])
        universe = set(catalogue.mapped("module_name"))
        by_module = {s.module_name: s.name for s in catalogue}
        for tenant in self:
            installed = {
                m for m in (tenant.installed_modules or "").split(",")
                if m}
            names = []
            lines = []
            pending = False
            for sector in tenant.sector_ids:
                names.append(sector.name)
                if sector.module_name in installed:
                    lines.append(_("%(s)s — installed",
                                   s=sector.name))
                else:
                    pending = True
                    lines.append(_(
                        "%(s)s — NOT installed (tick recorded; "
                        "provision or Apply sectors)", s=sector.name))
            # Catalogue modules that sit in the tenant although they
            # are no longer ticked here: activation is one-way, so say
            # so instead of pretending they are off.
            ticked = set(tenant.sector_ids.mapped("module_name"))
            stray = sorted((universe & installed) - ticked)
            for module_name in stray:
                lines.append(_(
                    "%(s)s — installed in the tenant but NOT ticked "
                    "here (activation is one-way; removal needs the "
                    "danger-zone confirmation)",
                    s=by_module.get(module_name, module_name)))
            if tenant.sector_failed:
                pending = True
                lines.append(_(
                    "LAST APPLY FAILED — the tenant is only partially "
                    "activated. See 'Last sector failure'."))
            tenant.sector_summary = ", ".join(names)
            tenant.sector_pending = pending
            tenant.sector_status = "\n".join(lines)

    def _sector_protected_modules(self):
        """Dependency closure of every sector module ACTIVE in this
        tenant — ticked here OR simply present in the synced installed
        snapshot. Activation is one-way, so an unticked-but-installed
        sector is still live (possibly holding tenant data) and its
        dependencies deserve the same downgrade protection as a
        ticked sector's."""
        self.ensure_one()
        installed = {
            m for m in (self.installed_modules or "").split(",") if m}
        catalogue = set(self.env["esy.saas.sector"].sector_universe())
        active = set(self.sector_ids.mapped("module_name"))
        active |= catalogue & installed
        if not active:
            return set()
        return self.env["esy.saas.sector"].module_dependency_closure(
            sorted(active))

    def get_sector_plan(self):
        """Pure sector diff for this tenant (no RPC): what 'Apply
        sectors' would install, and which installed catalogue modules
        are unticked (removal candidates — acted on only under the
        explicit danger-zone confirmation)."""
        self.ensure_one()
        installed = {
            m for m in (self.installed_modules or "").split(",") if m}
        wanted = self.sector_ids.mapped("module_name")
        catalogue = set(self.env["esy.saas.sector"].sector_universe())
        return {
            "wanted": wanted,
            "to_install": [m for m in wanted if m not in installed],
            "installed": [m for m in wanted if m in installed],
            "unticked_installed": sorted(
                (catalogue & installed) - set(wanted)),
        }

    @api.depends("db_name", "subdomain", "package_id", "admin_login",
                 "admin_email", "start_as", "name", "sector_ids")
    def _compute_provision_command(self):
        for tenant in self:
            days = 14 if tenant.start_as == "trial" else 365
            package = tenant.package_id.code if tenant.package_id else "full"
            if tenant.start_as == "trial":
                # Trials always run the FULL package (market standard:
                # 14 days, everything included, no card).
                package = "full"
            command = (
                "python3 tools/saas/provision_tenant.py "
                "--db %s --subdomain %s --package %s --company %r "
                "--admin-login %s --admin-email %s --state %s --days %s"
            ) % (
                tenant.db_name or tenant.subdomain or "<db>",
                tenant.subdomain or "<subdomain>",
                package,
                tenant.name or "",
                tenant.admin_login or "admin",
                tenant.admin_email or "",
                tenant.start_as or "trial",
                days,
            )
            sectors = tenant.sector_ids.mapped("module_name")
            if sectors:
                command += " --sectors %s" % ",".join(sectors)
            tenant.provision_command = command

    # ------------------------------------------------------------------
    # XML-RPC plumbing
    # ------------------------------------------------------------------
    def _tenant_url(self):
        self.ensure_one()
        ICP = self.env["ir.config_parameter"].sudo()
        scheme = ICP.get_param("esy_saas.url_scheme", "https")
        domain = ICP.get_param("esy_saas.base_domain", "odooesy.com")
        port = ICP.get_param("esy_saas.url_port", "")
        url = "%s://%s.%s" % (scheme, self.subdomain, domain)
        if port:
            url += ":%s" % port
        return url

    def _rpc(self):
        """Return (models_proxy, uid) authenticated as the provider."""
        self.ensure_one()
        if not self.provider_password:
            raise UserError(_(
                "No provider password stored for this tenant. Run "
                "provisioning first (it prints the password once) and "
                "save it here."))
        url = self._tenant_url()
        try:
            common = xmlrpc.client.ServerProxy(url + "/xmlrpc/2/common")
            uid = common.authenticate(
                self.db_name, self.provider_login,
                self.provider_password, {})
            if not uid:
                raise UserError(_(
                    "Provider authentication failed on tenant %(db)s "
                    "(login %(login)s). Wrong password, or the tenant "
                    "server is enforcing a block on this account.",
                    db=self.db_name, login=self.provider_login))
            models_proxy = xmlrpc.client.ServerProxy(url + "/xmlrpc/2/object")
        except UserError:
            raise
        except Exception as exc:  # connection problems etc.
            raise UserError(_(
                "Cannot reach tenant at %(url)s: %(err)s",
                url=url, err=exc)) from exc
        return models_proxy, uid

    def _rpc_exec(self, proxy, uid, model, method, args=None, kwargs=None):
        return proxy.execute_kw(
            self.db_name, uid, self.provider_password,
            model, method, args or [], kwargs or {})

    def _rpc_get_params(self, proxy, uid):
        rows = self._rpc_exec(
            proxy, uid, "ir.config_parameter", "search_read",
            [[("key", "like", "esy_saas.")]], {"fields": ["key", "value"]})
        return {row["key"]: row["value"] for row in rows}

    def _rpc_set_params(self, proxy, uid, mapping):
        for key, value in mapping.items():
            self._rpc_exec(
                proxy, uid, "ir.config_parameter", "set_param",
                [key, value if value is not False else False])

    def _log_op(self, op_type, summary, failed=False):
        self.env["esy.saas.operation"].create({
            "tenant_id": self.id,
            "type": op_type,
            "summary": summary,
            "state": "failed" if failed else "done",
        })

    # ------------------------------------------------------------------
    # Actions
    # ------------------------------------------------------------------
    def action_provision_info(self):
        """Record the intent + show the operator his next step.

        Database creation deliberately stays a CLI action (the web
        database manager is locked in SaaS mode); this button logs the
        operation and points at the computed provisioning command.
        """
        for tenant in self:
            tenant._log_op(
                "provision",
                _("Provisioning requested. Run on the SaaS host:\n%s")
                % tenant.provision_command)
        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {
                "title": _("Provisioning is a host CLI action"),
                "message": _(
                    "Copy the 'Provisioning command' from the tenant "
                    "form and run it on the SaaS host, then click "
                    "'Mark provisioned / Sync'."),
                "type": "warning",
            },
        }

    def action_provision_button(self):
        """Provision this tenant from the panel (SaaS admin, draft only).

        Spawns the bundled ``tools/provision_tenant.py`` — the same
        authoritative CLI the panel otherwise shows as a command — as
        a DETACHED background process and returns immediately. A full
        install takes minutes and must never block the (single) web
        worker, so the button never waits for it. The tenant stays in
        'draft' until the operator clicks 'Mark provisioned / Sync'
        (existing flow) to verify it is live and mark it.

        Safety bounds (deliberate, see module README):
        * Only the SaaS Administrator group (the view button is
          group-gated too; this is defense in depth).
        * Only a draft tenant, and only when its database does not
          exist yet — never provision twice, never overwrite.
        * No shell: a fixed script, a fixed argv built from validated
          tenant fields only (subdomain/package are allow-listed).
        * No secret is hardcoded, logged, or shown except the client
          admin password, which is displayed ONCE in the result
          notification (same "printed once" rule as the CLI).
        * The child odoo processes get their DB connection from this
          process's own config via PG* env vars (PGHOST / PGPORT /
          PGUSER / PGPASSWORD — those are the names Odoo reads, not
          ODOO_DB_*); no password is written to any file. The run log
          (0600, container-local) may contain the CLI JSON summary
          with both passwords — treat it as sensitive.
        """
        self.ensure_one()
        # --- group gate (defense in depth) ---
        if not self.env.user.has_group(
                "esy_saas_manager.group_saas_admin"):
            raise UserError(
                _("هذا الإجراء مخصص لمسؤول SaaS فقط."))
        # --- only a draft (not yet provisioned) tenant ---
        if self.state != "draft":
            raise UserError(
                _("هذا العميل مُجهَّز بالفعل (الحالة: %s) — لا يمكن "
                  "تجهيزه مرتين.") % self.state)
        # --- a previous background run still going? refuse, don't double-spawn ---
        # (a zombie/defunct PID counts as finished, not running)
        if self.provisioning_started and self.provisioning_pid:
            if _pid_running(self.provisioning_pid):
                raise UserError(
                    _("التجهيز يعمل بالفعل لهذا العميل منذ %s — "
                      "انتظر انتهاءه، وسجل التشغيل: %s")
                    % (self.provisioning_started,
                       "/tmp/odoo-saas-provision-%s.log"
                       % (self.db_name or self.subdomain or "")))
            # else: previous run finished (ok or failed) — allow retry
        # --- validate subdomain / database name (DNS label + PG identifier) ---
        subdomain = (self.subdomain or "").strip().lower()
        db_name = (self.db_name or subdomain).strip().lower()
        if not subdomain or not re.fullmatch(
                r"[a-z0-9]([a-z0-9-]*[a-z0-9])?", subdomain):
            raise UserError(
                _("النطاق الفرعي غير صالح — استخدم أحرفاً إنجليزية "
                  "صغيرة وأرقاماً وشرطات فقط."))
        if not db_name or not re.fullmatch(r"[a-z_][a-z0-9_]*", db_name) \
                or len(db_name) > 63:
            raise UserError(_("اسم قاعدة البيانات غير صالح."))
        # --- refuse if the database already exists ---
        self.env.cr.execute(
            "SELECT 1 FROM pg_database WHERE datname = %s", (db_name,))
        if self.env.cr.fetchone():
            raise UserError(
                _("توجد قاعدة بيانات باسم «%s» بالفعل — احذفها أولاً "
                  "أو غيّر النطاق الفرعي.") % db_name)
        # --- package / sectors / days (same rules as the CLI) ---
        package = self.package_id.code if self.package_id else "full"
        if package not in ("basic", "commercial", "full"):
            raise UserError(_("الباقة غير معروفة: %s") % package)
        if self.start_as == "trial":
            package = "full"
            days = 14
        else:
            days = 365
        sectors = self.sector_ids.mapped("module_name")
        # --- generate both passwords (same generator as the CLI) ---
        admin_password = secrets.token_urlsafe(18)
        provider_password = secrets.token_urlsafe(18)
        # --- resolve the bundled script (inside this module) ---
        module_path = os.path.dirname(
            os.path.dirname(os.path.abspath(__file__)))
        script = os.path.join(module_path, "tools", "provision_tenant.py")
        if not os.path.isfile(script):
            raise UserError(
                _("ملف التجهيز غير موجود في الوحدة "
                  "(tools/provision_tenant.py)."))
        # --- store the provider password now (the CLI receives it too) ---
        self.write({"provider_password": provider_password})
        # --- run log (0600: the CLI prints both passwords in its JSON summary) ---
        log_path = "/tmp/odoo-saas-provision-%s.log" % db_name
        log_fd = os.open(
            log_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        # --- DB connection for the child odoo processes (this process's own config) ---
        # Odoo reads the DB connection from the PG* env vars (PGHOST /
        # PGPORT / PGUSER / PGPASSWORD), NOT from ODOO_DB_* — the
        # odoo.conf in the container deliberately holds no db_* lines.
        env = dict(os.environ)
        env["PGHOST"] = str(config.get("db_host") or "db")
        env["PGPORT"] = str(config.get("db_port") or 5432)
        env["PGUSER"] = str(config.get("db_user") or "odoo")
        env["PGPASSWORD"] = str(config.get("db_password") or "")
        argv = [
            sys.executable, script,
            "--config", "/etc/odoo/odoo.conf",
            "--odoo-bin", "odoo",
            "--db", db_name,
            "--subdomain", subdomain,
            "--package", package,
            "--company", self.name or "",
            "--admin-login", self.admin_login or "admin",
            "--admin-email", self.admin_email or "",
            "--admin-password", admin_password,
            "--provider-password", provider_password,
            "--state", self.start_as or "trial",
            "--days", str(days),
        ]
        if sectors:
            argv += ["--sectors", ",".join(sectors)]
        try:
            log_fh = os.fdopen(log_fd, "w", encoding="utf-8",
                               errors="replace")
            proc = subprocess.Popen(
                argv, stdout=log_fh, stderr=subprocess.STDOUT,
                env=env, start_new_session=True, close_fds=True)
            log_fh.close()
        except Exception as exc:  # noqa: BLE001 - report spawn failure plainly
            try:
                os.close(log_fd)
            except OSError:
                pass
            raise UserError(
                _("تعذّر بدء التجهيز: %s") % exc) from exc
        # --- record the run (no password in the log) ---
        self.write({
            "provisioning_started": fields.Datetime.now(),
            "provisioning_pid": proc.pid,
        })
        self._log_op(
            "provision",
            _("بدأ التجهيز من اللوحة في الخلفية (قاعدة البيانات: %s، "
              "الباقة: %s). سجل التشغيل: %s — بعد انتهائه اضغط "
              "«تم التجهيز / مزامنة».")
            % (db_name, package, log_path))
        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {
                "title": _("بدأ تجهيز العميل"),
                "message": _(
                    "التجهيز يعمل الآن في الخلفية (قد يستغرق دقائق). "
                    "كلمة مرور مدير العميل — تظهر مرة واحدة فقط، "
                    "احفظها الآن: %s") % admin_password,
                "type": "success",
                "sticky": True,
            },
        }

    def action_sync(self):
        """Pull the tenant's real state (agent params, users, modules)."""
        for tenant in self:
            proxy, uid = tenant._rpc()
            params = tenant._rpc_get_params(proxy, uid)
            modules = tenant._rpc_exec(
                proxy, uid, "ir.module.module", "search_read",
                [[("state", "=", "installed")]], {"fields": ["name"]})
            user_count = tenant._rpc_exec(
                proxy, uid, "res.users", "search_count",
                [[("share", "=", False), ("active", "=", True)]])
            agent_state = params.get("esy_saas.state")
            expiry = params.get("esy_saas.expiry_date")
            vals = {
                "installed_modules": ",".join(
                    sorted(m["name"] for m in modules)),
                "user_count": user_count,
                "last_sync": fields.Datetime.now(),
                "sectors_synced": params.get("esy_saas.sectors") or "",
            }
            if expiry:
                vals["expiry_date"] = expiry
            if agent_state == "suspended":
                vals["state"] = "suspended"
            elif agent_state in ("trial", "active"):
                vals["state"] = agent_state
                if expiry:
                    exp = fields.Date.from_string(expiry)
                    today = fields.Date.context_today(tenant)
                    if (today - exp).days > tenant.grace_days:
                        vals["state"] = "expired"
            tenant.write(vals)
            tenant._log_op(
                "sync",
                _("Synced: state=%(s)s users=%(u)s modules=%(m)s",
                  s=vals.get("state", tenant.state), u=user_count,
                  m=len(modules)))
        return True

    def action_mark_provisioned(self):
        """After the CLI ran: verify by syncing, then set the state."""
        for tenant in self:
            tenant.action_sync()
            if tenant.state == "draft":
                tenant.state = tenant.start_as
            tenant._log_op(
                "provision", _("Tenant verified live and marked %s.")
                % tenant.state)
        return True

    def action_renew(self):
        for tenant in self:
            today = fields.Date.context_today(tenant)
            base = max(today, tenant.expiry_date or today)
            new_expiry = base + timedelta(days=tenant.renew_days or 30)
            proxy, uid = tenant._rpc()
            tenant._rpc_set_params(proxy, uid, {
                "esy_saas.expiry_date": new_expiry.isoformat(),
                "esy_saas.state": "active",
                "esy_saas.warn_stage": "",
            })
            tenant.write({"expiry_date": new_expiry, "state": "active"})
            tenant._log_op(
                "renew",
                _("Renewed by %(d)s days — new expiry %(e)s.",
                  d=tenant.renew_days or 30, e=new_expiry))
        return True

    def action_suspend(self):
        for tenant in self:
            proxy, uid = tenant._rpc()
            tenant._rpc_set_params(proxy, uid, {
                "esy_saas.state": "suspended"})
            tenant.write({
                "state_before_suspend": tenant.state,
                "state": "suspended",
            })
            tenant._log_op(
                "suspend",
                _("Suspended: tenant users are blocked at login; "
                  "the provider account still enters. Data untouched."))
        return True

    def action_reactivate(self):
        for tenant in self:
            back = tenant.state_before_suspend
            if back not in ("trial", "active"):
                back = "active"
            proxy, uid = tenant._rpc()
            tenant._rpc_set_params(proxy, uid, {"esy_saas.state": back})
            tenant.write({"state": back, "state_before_suspend": False})
            tenant._log_op(
                "reactivate", _("Reactivated to state %s.") % back)
        return True

    def action_convert_trial(self):
        for tenant in self:
            if tenant.state != "trial":
                raise UserError(_("Only a trial tenant can be converted."))
            proxy, uid = tenant._rpc()
            tenant._rpc_set_params(proxy, uid, {"esy_saas.state": "active"})
            tenant.write({"state": "active"})
            tenant._log_op(
                "convert",
                _("Trial converted to a paid active subscription."))
        return True

    def action_change_package(self):
        """Apply the form's package to the tenant (install/uninstall).

        Upgrade installs the missing modules. Downgrade additionally
        UNINSTALLS the extra package modules — destructive (their data
        is deleted in the tenant), hence the explicit confirm flag.
        """
        for tenant in self:
            if not tenant.package_id:
                raise UserError(_("Set a package first."))
            if not tenant.installed_modules:
                raise UserError(_(
                    "Sync the tenant first so the installed-module "
                    "snapshot is known."))
            current = [
                m for m in tenant.installed_modules.split(",") if m]
            target = tenant.package_id.get_module_list()
            diff = self.env["esy.saas.package"].compute_diff(
                current, target,
                universe=self.env["esy.saas.package"].package_universe())
            proxy, uid = tenant._rpc()
            if diff["to_install"]:
                ids = tenant._rpc_exec(
                    proxy, uid, "ir.module.module", "search",
                    [[("name", "in", diff["to_install"])]])
                if ids:
                    tenant._rpc_exec(
                        proxy, uid, "ir.module.module",
                        "button_immediate_install", [ids])
                tenant._rpc_set_params(proxy, uid, {
                    "esy_saas.plan": tenant.package_id.code,
                    "esy_saas.max_users": str(
                        tenant.package_id.max_users),
                })
                tenant._log_op(
                    "upgrade",
                    _("Installed modules: %s")
                    % ", ".join(diff["to_install"]))
            if diff["to_remove"]:
                if not tenant.confirm_downgrade:
                    tenant._log_op(
                        "downgrade",
                        _("Package set to %(p)s. NOT uninstalled "
                          "(confirmation flag off): %(m)s",
                          p=tenant.package_id.code,
                          m=", ".join(diff["to_remove"])))
                    continue
                universe = set()
                for pkg in self.env["esy.saas.package"].search([]):
                    universe.update(pkg.get_module_list())
                removable = [m for m in diff["to_remove"] if m in universe]
                # Sector protection: a module that an ACTIVE sector
                # depends on (esy_payroll → mohammed_hr, esy_signature
                # → esy_sale_contract) was pulled in by sector
                # activation, not by the package — a downgrade must
                # never uninstall it from under the sector. "Active"
                # includes sectors that are merely INSTALLED in the
                # tenant (activation is one-way: an unticked sector
                # can still hold live tenant data).
                protected = tenant._sector_protected_modules()
                blocked = [m for m in removable if m in protected]
                if blocked:
                    removable = [
                        m for m in removable if m not in protected]
                    tenant._log_op(
                        "downgrade",
                        _("Kept (dependency of an active sector): "
                          "%s") % ", ".join(blocked))
                if removable:
                    ids = tenant._rpc_exec(
                        proxy, uid, "ir.module.module", "search",
                        [[("name", "in", removable)]])
                    if ids:
                        tenant._rpc_exec(
                            proxy, uid, "ir.module.module",
                            "button_immediate_uninstall", [ids])
                    tenant._log_op(
                        "downgrade",
                        _("UNINSTALLED modules (their tenant data was "
                          "deleted): %s") % ", ".join(removable),
                        )
                # The confirmation is consumed by this run: a
                # destructive-action flag must never stay armed for a
                # future, unrelated click.
                tenant.confirm_downgrade = False
            try:
                tenant.action_sync()
            except Exception as exc:  # noqa: BLE001 - never let a
                # sync failure roll back the operation log of changes
                # that already happened inside the tenant (they are
                # remote and cannot be undone by a local rollback).
                tenant._log_op(
                    "note",
                    _("Post-package-change sync failed: %s") % exc,
                    failed=True)
        return True

    def action_apply_sectors(self):
        """Push the ticked sector set into an EXISTING tenant.

        Each missing sector module is installed separately over the
        same XML-RPC channel as package changes, so a failure names
        its module. Failures are logged as failed operations AND
        stored on the tenant (``sector_failed``): a partially
        activated tenant is always flagged, never silent. The
        tenant-side record (``esy_saas.sectors``) is rewritten to the
        sector set actually in effect in the tenant (previously
        installed + successfully installed now), a final sync
        reconciles the panel with what the tenant actually runs, and
        the post-sync state is re-checked before success is declared.

        Removal is NOT part of the normal flow — activation is
        one-way. Catalogue modules that are installed but no longer
        ticked are uninstalled only under the danger-zone
        confirmation flag; otherwise they are reported in the
        operation log and stay installed. The confirmation flag is
        consumed by the run: it never stays armed for a later click.
        """
        failed_tenants = []
        for tenant in self:
            if tenant.state == "draft":
                raise UserError(_(
                    "This tenant is not provisioned yet: its ticked "
                    "sectors are installed by the provisioning command "
                    "shown on the form."))
            if not tenant.installed_modules:
                raise UserError(_(
                    "Sync the tenant first so the installed-module "
                    "snapshot is known."))
            plan = tenant.get_sector_plan()
            proxy, uid = tenant._rpc()
            failures = []
            installed_now = []
            for module_name in plan["to_install"]:
                try:
                    ids = tenant._rpc_exec(
                        proxy, uid, "ir.module.module", "search",
                        [[("name", "=", module_name)]])
                    if not ids:
                        raise UserError(_(
                            "Module %(m)s was not found in the tenant "
                            "database.", m=module_name))
                    tenant._rpc_exec(
                        proxy, uid, "ir.module.module",
                        "button_immediate_install", [ids])
                    installed_now.append(module_name)
                except Exception as exc:  # noqa: BLE001 - per-module
                    failures.append("%s: %s" % (module_name, exc))
                    tenant._log_op(
                        "sector",
                        _("FAILED to install sector module %(m)s: "
                          "%(e)s", m=module_name, e=exc),
                        failed=True)
            if installed_now:
                tenant._log_op(
                    "sector",
                    _("Sector modules installed: %s")
                    % ", ".join(installed_now))
            removal_armed = bool(tenant.confirm_sector_removal)
            if plan["unticked_installed"]:
                if removal_armed:
                    removed = []
                    already_absent = []
                    for module_name in plan["unticked_installed"]:
                        try:
                            ids = tenant._rpc_exec(
                                proxy, uid, "ir.module.module", "search",
                                [[("name", "=", module_name),
                                  ("state", "=", "installed")]])
                            if ids:
                                tenant._rpc_exec(
                                    proxy, uid, "ir.module.module",
                                    "button_immediate_uninstall", [ids])
                                removed.append(module_name)
                            else:
                                already_absent.append(module_name)
                        except Exception as exc:  # noqa: BLE001
                            failures.append(
                                "%s (removal): %s" % (module_name, exc))
                            tenant._log_op(
                                "sector_remove",
                                _("FAILED to uninstall sector module "
                                  "%(m)s: %(e)s",
                                  m=module_name, e=exc),
                                failed=True)
                    if removed:
                        tenant._log_op(
                            "sector_remove",
                            _("UNINSTALLED sector modules (their "
                              "tenant data was deleted): %s")
                            % ", ".join(removed))
                    if already_absent:
                        tenant._log_op(
                            "sector_remove",
                            _("Sector modules already absent in the "
                              "tenant (nothing to uninstall): %s")
                            % ", ".join(already_absent))
                else:
                    tenant._log_op(
                        "sector",
                        _("Still installed but no longer ticked "
                          "(activation is one-way; NOT removed — the "
                          "removal confirmation flag is off): %s")
                        % ", ".join(plan["unticked_installed"]))
            # The tenant-side record names the set actually in
            # effect: wanted modules that were already installed or
            # were installed by this run — never modules whose
            # install just failed.
            effective = [
                m for m in plan["wanted"]
                if m in plan["installed"] or m in installed_now]
            try:
                tenant._rpc_set_params(proxy, uid, {
                    "esy_saas.sectors": ",".join(effective),
                })
            except Exception as exc:  # noqa: BLE001
                failures.append("esy_saas.sectors write: %s" % exc)
                tenant._log_op(
                    "sector",
                    _("FAILED to write the tenant-side sector set: "
                      "%s") % exc,
                    failed=True)
            synced = True
            try:
                tenant.action_sync()
            except Exception as exc:  # noqa: BLE001
                synced = False
                failures.append("post-apply sync: %s" % exc)
                tenant._log_op(
                    "sector",
                    _("Post-apply sync failed: %s") % exc,
                    failed=True)
            if synced:
                # Re-check against the FRESH snapshot: an install
                # that reported success but did not land (silent
                # tenant-side rollback) must not be declared done.
                reported = {f.split(":")[0] for f in failures}
                still_missing = [
                    m for m in tenant.get_sector_plan()["to_install"]
                    if m not in reported]
                if still_missing:
                    failures.append(
                        "still not installed after apply: %s"
                        % ", ".join(still_missing))
                    tenant._log_op(
                        "sector",
                        _("Sector modules still NOT installed after "
                          "apply: %s") % ", ".join(still_missing),
                        failed=True)
            vals = {"sector_failed": "\n".join(failures) or False}
            if removal_armed:
                # Consumed — see the docstring.
                vals["confirm_sector_removal"] = False
            tenant.write(vals)
            if failures:
                failed_tenants.append(tenant.name)
        if failed_tenants:
            return {
                "type": "ir.actions.client",
                "tag": "display_notification",
                "params": {
                    "title": _("Sector activation incomplete"),
                    "message": _(
                        "Some sector changes failed on: %(t)s — the "
                        "tenant(s) are flagged. Details in 'Last "
                        "sector failure' and the operation log.",
                        t=", ".join(failed_tenants)),
                    "type": "danger",
                },
            }
        return True

    # ------------------------------------------------------------------
    @api.model
    def _cron_refresh_states(self):
        """Display-level housekeeping: flip trial/active tenants that
        are past expiry+grace to 'expired' in the console. (Real
        enforcement lives in the tenant's agent regardless.)"""
        today = fields.Date.context_today(self)
        tenants = self.search([("state", "in", ("trial", "active")),
                               ("expiry_date", "!=", False)])
        for tenant in tenants:
            if (today - tenant.expiry_date).days > tenant.grace_days:
                tenant.state = "expired"
                tenant._log_op(
                    "note",
                    _("Console state flipped to Expired (past grace)."))
