from collections import defaultdict
from datetime import timedelta

from odoo import api, fields, models, _
from odoo.exceptions import AccessError, ValidationError


OPEN_WORKLOAD_STATES = ("open", "waiting_internal", "escalated")
# States that still count as "the conversation" for a customer on a number.
# Only closed / spam / blocked are terminal: the inbound connector reuses a
# conversation in any of these states instead of creating a new one, and the
# unique-open-conversation rule below uses the same boundary.
NON_TERMINAL_STATES = (
    "new",
    "unassigned",
    "open",
    "waiting_customer",
    "waiting_internal",
    "escalated",
    "resolved",
)


class FlousflowWhatsappConversation(models.Model):
    _name = "flousflow.whatsapp.conversation"
    _description = "Flous Flow WhatsApp Conversation"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _order = "last_message_at desc, id desc"
    _check_company_auto = True

    name = fields.Char(required=True, default="/", copy=False, readonly=True, index=True)
    company_id = fields.Many2one(
        "res.company",
        required=True,
        default=lambda self: self.env.company,
        index=True,
        ondelete="cascade",
    )
    number_id = fields.Many2one(
        "flousflow.whatsapp.number",
        required=True,
        check_company=True,
        index=True,
        ondelete="restrict",
    )
    team_id = fields.Many2one(
        "flousflow.whatsapp.team",
        required=True,
        check_company=True,
        index=True,
        ondelete="restrict",
    )
    partner_id = fields.Many2one("res.partner", check_company=True, ondelete="set null", index=True)
    lead_id = fields.Many2one("crm.lead", check_company=True, ondelete="set null", index=True)
    assigned_user_id = fields.Many2one(
        "res.users",
        check_company=True,
        ondelete="set null",
        index=True,
        tracking=True,
    )
    assigned_at = fields.Datetime(copy=False, readonly=True)
    state = fields.Selection(
        [
            ("new", "New"),
            ("unassigned", "Unassigned"),
            ("open", "Open"),
            ("waiting_customer", "Waiting for Customer"),
            ("waiting_internal", "Waiting for Internal Action"),
            ("escalated", "Escalated"),
            ("resolved", "Resolved"),
            ("closed", "Closed"),
            ("spam", "Spam"),
            ("blocked", "Blocked"),
        ],
        required=True,
        default="new",
        tracking=True,
        index=True,
    )
    priority = fields.Selection(
        [("0", "Normal"), ("1", "Important"), ("2", "Urgent")],
        required=True,
        default="0",
        index=True,
    )
    customer_phone_normalized = fields.Char(required=True, index=True)
    customer_display_name = fields.Char(
        string="WhatsApp Display Name",
        help="Profile name reported by WhatsApp. This does not create a contact.",
    )
    first_customer_message_at = fields.Datetime(copy=False)
    waiting_since = fields.Datetime(copy=False)
    first_response_at = fields.Datetime(copy=False)
    # Last inbound customer message, never cleared by an outbound reply.
    # Used for the follow-up reply SLA (via response_due_at) and for the
    # 24-hour customer-service window (is_within_service_window).
    last_inbound_at = fields.Datetime(copy=False, index=True)
    # Stored key that is only set while the conversation is non-terminal.
    # It backs the partial-uniqueness rule: PostgreSQL treats NULL as
    # distinct, so several closed/spam/blocked conversations may share one
    # phone, but only one non-terminal conversation per (company, number,
    # phone) can exist. See _compute_active_conversation_key and
    # _open_conversation_unique below.
    active_conversation_key = fields.Char(
        compute="_compute_active_conversation_key",
        store=True,
        readonly=True,
        copy=False,
        index=True,
    )
    response_due_at = fields.Datetime(copy=False, index=True)
    assignment_release_at = fields.Datetime(copy=False, index=True)
    last_message_at = fields.Datetime(default=fields.Datetime.now, index=True)
    sla_state = fields.Selection(
        [("ok", "On Time"), ("warning", "Warning"), ("breached", "Breached"), ("paused", "Paused")],
        required=True,
        default="ok",
        index=True,
    )
    lock_ids = fields.One2many(
        "flousflow.whatsapp.conversation.lock",
        "conversation_id",
        string="Write Locks",
    )
    # Set when automatic routing defers this conversation because it
    # arrived outside the number/team working hours (see
    # assign_available_agent). The conversation waits in the queue
    # (state "unassigned") and the retry cron assigns it when working
    # hours resume. Cleared on assignment or on a manual claim.
    outside_working_hours = fields.Boolean(
        string="Outside Working Hours",
        default=False,
        readonly=True,
        copy=False,
        index=True,
        help="This conversation arrived outside the team's working hours and is waiting in the queue.",
    )
    whatsapp_message_ids = fields.One2many(
        "flousflow.whatsapp.message", "conversation_id", string="WhatsApp Messages"
    )
    # Systray unread badge (19.0.1.9.0): the shared inbox's team-level
    # read state. This is a SHARED team inbox (one write lock, one
    # assignee, a global waiting_since), so "unread" is a property of
    # the conversation, not of each agent: the counter rises by one
    # for every inbound customer message (message create hook) and
    # returns to zero the moment ANY authorized user opens the
    # conversation in the inbox (inbox_load_messages, the single path
    # every inbox open goes through). Both hooks maintain it with
    # atomic SQL updates, so it is system bookkeeping only: readonly
    # here, never written from a form, and backfilled once by the
    # 19.0.1.9.0 migration for conversations that predate the field.
    unread_count = fields.Integer(
        string="Unread Messages", default=0, readonly=True, copy=False
    )

    # Partial uniqueness, implemented as a plain UNIQUE constraint on a
    # computed key that is NULL for terminal conversations. Odoo 19
    # _sql_constraints / models.Constraint cannot express a PostgreSQL
    # partial index (CREATE UNIQUE INDEX ... WHERE ...), so the computed
    # key is the supported equivalent. company_id is part of the key:
    # the same customer phone on the same number of another company is a
    # different conversation (multi-company isolation). number_id alone
    # would already imply the company (a number belongs to one company),
    # but keeping company_id explicit makes the isolation rule visible
    # and keeps the constraint correct even if numbers are ever shared.
    # LIMIT: databases that already contain two non-terminal conversations
    # for the same (company, number, phone) must be de-duplicated (close
    # all but the newest) before upgrading, or the upgrade fails while
    # creating this constraint. The create/write guards below raise a
    # clean ValidationError for the same case at runtime.
    _open_conversation_unique = models.Constraint(
        "UNIQUE(company_id, number_id, active_conversation_key)",
        "There is already an open conversation for this customer on this WhatsApp number.",
    )

    @api.depends("state", "customer_phone_normalized")
    def _compute_active_conversation_key(self):
        for conversation in self:
            if conversation.state in NON_TERMINAL_STATES:
                conversation.active_conversation_key = (
                    conversation.customer_phone_normalized or False
                )
            else:
                conversation.active_conversation_key = False

    def _check_no_open_conversation(self, number_id, phone, company_id, exclude_id=False):
        """Raise if a non-terminal conversation already exists for the key.

        Called under a pg_advisory_xact_lock on (number, phone) taken by
        create/write, so two concurrent creates cannot both pass the
        check. The DB constraint above is the final guard.
        """
        domain = [
            ("company_id", "=", company_id),
            ("number_id", "=", number_id),
            ("customer_phone_normalized", "=", phone),
            ("state", "in", list(NON_TERMINAL_STATES)),
        ]
        if exclude_id:
            domain.append(("id", "!=", exclude_id))
        if self.sudo().search_count(domain, limit=1):
            raise ValidationError(
                _("There is already an open conversation for this customer on this WhatsApp number.")
            )

    def _lock_open_conversation_key(self, number_id, phone):
        self.env.cr.execute(
            "SELECT pg_advisory_xact_lock(hashtext(%s), hashtext(%s))",
            [str(number_id), phone or ""],
        )

    def _realtime_users(self):
        self.ensure_one()
        teams = self.number_id.primary_team_id | self.number_id.allowed_team_ids
        users = (
            teams.member_ids
            | teams.supervisor_ids
            | self.number_id.allowed_user_ids
            | self.number_id.manager_user_id
        ) - self.number_id.denied_user_ids
        admin_group = self.env.ref("flousflow_whatsapp.group_whatsapp_admin")
        users |= admin_group.user_ids.filtered(
            lambda user: self.company_id in user.company_ids
        )
        return users.filtered(lambda user: user.active and not user.share)

    def _notify_realtime(self, event_type, message=False):
        for conversation in self:
            payload = {
                "conversation_id": conversation.id,
                "message_id": message.id if message else False,
                "event": event_type,
                "direction": message.direction if message else False,
                "source": message.source if message else False,
            }
            for partner in conversation._realtime_users().mapped("partner_id"):
                partner._bus_send("flousflow_whatsapp.message", payload)
        return True

    @api.model
    def inbox_lead_access(self):
        """Lead permissions for the current user, for the WhatsApp inbox.

        Round 4 (2026-11-24): the inbox hides the Lead button for users
        without write access on ``crm.lead`` (e.g. Executive Viewers,
        who are read-only). The decision is made HERE, on the server,
        from the real ``crm.lead`` access rights and the Executive
        Viewer group — the JS only renders what this returns and must
        never guess the permission itself. ``check_access_rights`` is
        model-level (record rules do not apply); the create/open paths
        in ``action_open_lead_wizard`` still enforce their own checks.

        Round 5 (2026-11-24): an Executive Viewer now HAS read access
        on ``crm.lead`` (read-only ACL in ir.model.access.csv plus the
        linked-conversation record rule in security.xml), so
        ``can_read_lead`` is True for them while ``can_write_lead``
        stays False. The inbox shows them a "View Lead" button ONLY
        when the selected conversation already has a linked lead;
        ``action_open_lead_wizard`` enforces the record rule per lead
        with ``check_access_rule`` before opening it read-only.
        """
        Lead = self.env["crm.lead"]
        return {
            "can_write_lead": Lead.check_access_rights("write", raise_exception=False),
            "can_read_lead": Lead.check_access_rights("read", raise_exception=False),
            "is_executive_viewer": self.env.user.has_group(
                "flousflow_whatsapp.group_whatsapp_executive"
            ),
        }

    def action_open_lead_wizard(self):
        self.ensure_one()
        if self.lead_id:
            # Round 4 (2026-11-24): fail fast when the caller cannot
            # even read CRM leads (e.g. an Executive Viewer reaching
            # this method directly via RPC). Previously the form action
            # was returned unchecked and the web client failed later
            # with a bare AccessError while reading the lead.
            self.lead_id.check_access_rights("read")
            if self.lead_id.check_access_rights("write", raise_exception=False):
                return {
                    "type": "ir.actions.act_window",
                    "name": _("CRM Lead"),
                    "res_model": "crm.lead",
                    "res_id": self.lead_id.id,
                    "view_mode": "form",
                }
            # Round 5 (2026-11-24): read-only view for users who can
            # read but not write CRM leads (Executive Viewer). The
            # record rule is enforced HERE, per lead, with
            # check_access_rule: check_access_rights above is
            # model-level only and would pass for ANY lead once the
            # read ACL exists, while the rule
            # (rule_crm_lead_executive_whatsapp) allows only leads
            # linked to a conversation of a company this user may
            # read. The returned form is read-only in the web client
            # (flags mode "readonly"); the read-only ACL is what
            # actually blocks any save, so a client that ignored the
            # flag still could not write. No create path is reachable
            # from here: this branch only opens an existing lead.
            self.lead_id.check_access_rule("read")
            return {
                "type": "ir.actions.act_window",
                "name": _("CRM Lead"),
                "res_model": "crm.lead",
                "res_id": self.lead_id.id,
                "view_mode": "form",
                "flags": {"mode": "readonly"},
            }
        # Round 5 (2026-11-24): a read-only user has nothing to view
        # when no lead is linked, and must never reach the create
        # wizard below (which is for the assigned agent only).
        if not self.env["crm.lead"].check_access_rights(
            "write", raise_exception=False
        ):
            raise AccessError(
                _("This conversation has no linked CRM lead to view.")
            )
        # Permission check FIRST (Phase 5 fix): the old code linked an
        # existing lead with sudo() before checking that the caller is the
        # assigned agent, so an unassigned agent could trigger a privileged
        # cross-conversation read and a write on this conversation. Only
        # the assigned agent may link or create a lead from here.
        if self.assigned_user_id != self.env.user:
            raise AccessError(
                _("Assign this conversation to yourself before creating a CRM lead.")
            )
        self._link_existing_whatsapp_lead()
        if self.lead_id:
            return {
                "type": "ir.actions.act_window",
                "name": _("CRM Lead"),
                "res_model": "crm.lead",
                "res_id": self.lead_id.id,
                "view_mode": "form",
            }
        view = self.env.ref(
            "flousflow_whatsapp.view_whatsapp_lead_wizard_form"
        )
        return {
            "type": "ir.actions.act_window",
            "name": _("Create CRM Lead"),
            "res_model": "flousflow.whatsapp.lead.wizard",
            "view_mode": "form",
            "view_id": view.id,
            "views": [(view.id, "form")],
            "target": "new",
            "context": {"default_conversation_id": self.id},
        }

    def _lock_whatsapp_lead_creation(self):
        self.ensure_one()
        self.env.cr.execute(
            "SELECT pg_advisory_xact_lock(%s, hashtext(%s))",
            [self.company_id.id, self.customer_phone_normalized],
        )

    def _can_link_lead_privileged(self):
        """True when this caller may trigger the privileged lead re-link.

        Phase 8 completion fix (2026-11-24): _find_existing_whatsapp_lead()
        reads other conversations of the same customer with sudo()
        (record rules hide other agents' conversations), so the
        permission check must happen BEFORE that read, inside this
        helper — not only at the two wizard entry points (which already
        check "assigned only": action_open_lead_wizard and
        lead_wizard.action_create_lead). The helper is also reached
        from create(), where no assigned agent exists yet, so an
        unauthorised caller must NOT raise here: create() would fail
        for a supervisor creating a conversation for a team they do
        not supervise, and for the admin user in tests. Instead
        _link_existing_whatsapp_lead() skips the privileged re-link
        and returns False; the assigned agent can still link the lead
        later from the wizard (which raises AccessError for anyone
        else first).

        Allowed: system code (connector ingest, cron — env.su), the
        assigned agent, a WhatsApp administrator, a supervisor of
        this conversation's team, or the manager of its number.
        """
        self.ensure_one()
        if self.env.su:
            return True
        user = self.env.user
        if self.assigned_user_id == user:
            return True
        if user.has_group("flousflow_whatsapp.group_whatsapp_admin"):
            return True
        if user in self.team_id.supervisor_ids:
            return True
        return user == self.number_id.manager_user_id

    def _find_existing_whatsapp_lead(self):
        self.ensure_one()
        # sudo() is limited to this single read: record rules hide other
        # agents' conversations, but a lead created from another
        # conversation of the SAME customer must be re-linked here. The
        # search is scoped to this company and this phone, so no
        # cross-company lead can ever leak through it. The caller check
        # lives in _link_existing_whatsapp_lead() via
        # _can_link_lead_privileged() — this method must never be
        # called on its own from user-facing code without that gate.
        linked = self.sudo().search(
            [
                ("id", "!=", self.id),
                ("company_id", "=", self.company_id.id),
                ("customer_phone_normalized", "=", self.customer_phone_normalized),
                ("lead_id", "!=", False),
            ],
            order="id",
            limit=1,
        )
        return linked.lead_id

    def _link_existing_whatsapp_lead(self):
        self.ensure_one()
        if self.lead_id:
            return self.lead_id
        # Phase 8 completion fix (2026-11-24): permission check BEFORE
        # the sudo() read in _find_existing_whatsapp_lead(). An
        # unauthorised caller (e.g. an unassigned agent reaching this
        # helper through create()) silently skips the privileged
        # re-link instead of triggering a privileged cross-conversation
        # read — raising here would break create() for supervisors and
        # for the admin user in tests, see _can_link_lead_privileged().
        # The write below stays without sudo() (Phase 5 fix): every
        # caller that passes the gate already holds write access on
        # this conversation (assigned agent via the agent-write rule,
        # supervisor via the supervisor rule, admin, or system code).
        if not self._can_link_lead_privileged():
            return False
        lead = self._find_existing_whatsapp_lead()
        if lead:
            values = {"lead_id": lead.id}
            if not self.partner_id and lead.partner_id:
                values["partner_id"] = lead.partner_id.id
            # No sudo() on the write (Phase 5 fix, gate added in Phase 8
            # completion): _can_link_lead_privileged() above already
            # checked that the user may act on this conversation, and
            # the assigned agent / supervisor holds write access on it.
            self.write(values)
        return lead

    def _auto_create_lead_from_inbound(self):
        """Create (or re-link) a CRM lead for an inbound conversation.

        Only used when the number has create_lead_automatically enabled
        (admin-configured per number). Runs as system from the connector
        ingest path, never as an agent: no agent permission is bypassed,
        because the connector acts for the number configuration, not for
        a user. The lead reuses the conversation partner when one is
        known and never invents a partner: contact name is the WhatsApp
        display name (or the phone itself), so the shared partner/lead
        used by Sales and Accounting stays the same record.
        """
        self.ensure_one()
        if self.lead_id:
            return self.lead_id
        self._link_existing_whatsapp_lead()
        if self.lead_id:
            return self.lead_id
        if not self.number_id.create_lead_automatically:
            return False
        display_name = self.customer_display_name or self.customer_phone_normalized
        lead = self.env["crm.lead"].sudo().create(
            {
                "name": _("WhatsApp - %s", display_name),
                "type": "lead",
                "partner_id": self.partner_id.id if self.partner_id else False,
                "contact_name": display_name,
                "phone": self.customer_phone_normalized,
                "company_id": self.company_id.id,
                "user_id": self.assigned_user_id.id if self.assigned_user_id else False,
            }
        )
        self.sudo().write({"lead_id": lead.id})
        self.sudo().message_post(
            body=_("CRM lead %s was created automatically from this conversation.", lead.display_name)
        )
        return lead

    def get_document_actions(self):
        self.ensure_one()
        # Read-only users (Executive Viewers) never send documents from
        # the inbox: return no actions instead of raising, so opening a
        # conversation stays readable for them. Agents keep the strict
        # number-access check below.
        if not self.env.user.has_group("flousflow_whatsapp.group_whatsapp_agent"):
            return []
        if not self.number_id.user_can_access(self.env.user):
            raise AccessError(_("You are not allowed to use this WhatsApp number."))
        return self.env["flousflow.whatsapp.document.provider"].get_actions(self)

    def action_open_document_wizard(self, provider_key):
        self.ensure_one()
        if self.assigned_user_id != self.env.user:
            raise AccessError(_("Only the assigned agent can send documents in this conversation."))
        if not self.partner_id:
            raise ValidationError(
                _("Create the CRM lead and contact before sending customer documents.")
            )
        return self.env["flousflow.whatsapp.document.provider"].open_wizard(
            provider_key, self
        )

    def action_open_transfer_wizard(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window", "name": "Transfer Conversation",
            "res_model": "flousflow.whatsapp.transfer.wizard", "view_mode": "form",
            "target": "new", "context": {"default_conversation_id": self.id},
        }

    def action_open_takeover_wizard(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window", "name": "Take Over Conversation",
            "res_model": "flousflow.whatsapp.takeover.wizard", "view_mode": "form",
            "target": "new", "context": {"default_conversation_id": self.id},
        }

    def action_open_purge_wizard(self):
        """Open the permanent-delete confirmation wizard (admins only).

        Message history is audit-protected in this module: no group
        holds a plain unlink right on messages and
        ``message.conversation_id`` is ondelete="restrict", so a
        conversation with messages cannot be deleted through the
        normal path at all. The ONLY way to erase one is this guarded
        flow: WhatsApp administrator group check here and again in
        ``action_purge_permanent``, an explicit confirmation wizard,
        and an immutable audit event written before anything is
        removed (see ``action_purge_permanent``).
        """
        if not self.env.user.has_group("flousflow_whatsapp.group_whatsapp_admin"):
            raise AccessError(
                _("Only a WhatsApp administrator can permanently delete a conversation.")
            )
        view = self.env.ref("flousflow_whatsapp.view_whatsapp_purge_wizard_form")
        return {
            "type": "ir.actions.act_window",
            "name": _("Permanently Delete Conversation"),
            "res_model": "flousflow.whatsapp.purge.wizard",
            "view_mode": "form",
            "view_id": view.id,
            "views": [(view.id, "form")],
            "target": "new",
            "context": {
                "default_conversation_ids": [(6, 0, self.ids)],
            },
        }

    def action_purge_permanent(self):
        """Permanently erase conversations WITH their messages.

        Guard rails, in order:
        1. The caller must belong to ``group_whatsapp_admin``; the
           check is repeated here (not only in the wizard / button
           visibility) so a direct RPC call by an agent or supervisor
           fails with AccessError and deletes nothing.
        2. An immutable ``flousflow.whatsapp.audit.event`` is written
           FIRST, while the conversation still exists, recording who
           deleted what: conversation reference, customer name and
           phone, and the exact message count. The event's
           conversation_id is ondelete="set null", so the proof
           survives the purge.
        3. Only then are the conversation's locks, transfer records,
           messages, and the attachments that belong solely to those
           messages removed — each with sudo() scoped to this method,
           after the group check. The general ACLs are unchanged:
           plain message unlink stays denied for everyone.
        The linked partner, the WhatsApp number, teams and every other
        conversation are never touched.
        """
        if not self.env.user.has_group("flousflow_whatsapp.group_whatsapp_admin"):
            raise AccessError(
                _("Only a WhatsApp administrator can permanently delete a conversation.")
            )
        Message = self.env["flousflow.whatsapp.message"]
        Attachment = self.env["ir.attachment"]
        AuditEvent = self.env["flousflow.whatsapp.audit.event"]
        Transfer = self.env["flousflow.whatsapp.transfer"]
        for conversation in self:
            messages = Message.sudo().search(
                [("conversation_id", "=", conversation.id)]
            )
            message_count = len(messages)
            customer = (
                conversation.partner_id.name
                or conversation.customer_display_name
                or "-"
            )
            # Attachments that belong solely to these messages: the
            # ones the messages point at, plus the ones filed under
            # the message model with one of these message ids.
            attachment_ids = set(messages.mapped("attachment_id").ids)
            if messages:
                attachment_ids |= set(
                    Attachment.sudo()
                    .search(
                        [
                            ("res_model", "=", Message._name),
                            ("res_id", "in", messages.ids),
                        ]
                    )
                    .ids
                )
            AuditEvent.sudo().create(
                {
                    "company_id": conversation.company_id.id,
                    "event_type": "conversation_purged",
                    "actor_user_id": self.env.user.id,
                    "conversation_id": conversation.id,
                    "number_id": conversation.number_id.id,
                    "occurred_at": fields.Datetime.now(),
                    "reason": _(
                        "Conversation %(ref)s (customer %(customer)s, phone "
                        "%(phone)s) was permanently deleted with its "
                        "%(count)s message(s) by a WhatsApp administrator.",
                        ref=conversation.name,
                        customer=customer,
                        phone=conversation.customer_phone_normalized,
                        count=message_count,
                    ),
                    "metadata_json": {
                        "conversation_name": conversation.name,
                        "customer_display_name": conversation.customer_display_name,
                        "customer_phone": conversation.customer_phone_normalized,
                        "partner_id": conversation.partner_id.id or False,
                        "partner_name": conversation.partner_id.name or False,
                        "message_count": message_count,
                        "attachment_count": len(attachment_ids),
                    },
                }
            )
            conversation.lock_ids.sudo().unlink()
            Transfer.sudo().search(
                [("conversation_id", "=", conversation.id)]
            ).unlink()
            messages.unlink()
            if attachment_ids:
                # Attachments filed under a deleted message (res_model /
                # res_id) are already removed by the framework together
                # with the message; exists() keeps only the survivors
                # (e.g. an attachment_id target filed elsewhere).
                survivors = Attachment.sudo().browse(sorted(attachment_ids)).exists()
                still_referenced = set(
                    Message.sudo()
                    .search([("attachment_id", "in", survivors.ids)])
                    .mapped("attachment_id")
                    .ids
                )
                removable = survivors.filtered(
                    lambda attachment: attachment.id not in still_referenced
                )
                if removable:
                    removable.unlink()
            conversation.sudo().unlink()
        return self.env["ir.actions.act_window"]._for_xml_id(
            "flousflow_whatsapp.action_whatsapp_conversations"
        )

    @api.model_create_multi
    def create(self, vals_list):
        sequence = self.env["ir.sequence"]
        for values in vals_list:
            if values.get("name", "/") == "/":
                values["name"] = sequence.next_by_code("flousflow.whatsapp.conversation") or "/"
            if values.get("number_id") and not values.get("team_id"):
                values["team_id"] = self.env["flousflow.whatsapp.number"].browse(
                    values["number_id"]
                ).primary_team_id.id
        # Phase 5: reject a second non-terminal conversation for the same
        # (company, number, phone) before the INSERT, under an advisory
        # lock, so concurrent inbound creates get a clean ValidationError
        # instead of a raw IntegrityError. The DB constraint remains the
        # final guard. The inbound connector already reuses the existing
        # conversation, so this path normally never triggers.
        for values in vals_list:
            state = values.get("state", "new")
            number_id = values.get("number_id")
            phone = values.get("customer_phone_normalized")
            if state in NON_TERMINAL_STATES and number_id and phone:
                company_id = values.get("company_id") or self.env.company.id
                self._lock_open_conversation_key(number_id, phone)
                self._check_no_open_conversation(number_id, phone, company_id)
        conversations = super().create(vals_list)
        for conversation in conversations.filtered(lambda item: not item.lead_id):
            conversation._link_existing_whatsapp_lead()
        return conversations

    def write(self, values):
        if {"state", "number_id", "customer_phone_normalized"} & set(values):
            for conversation in self:
                number_id = values.get("number_id", conversation.number_id.id)
                phone = values.get(
                    "customer_phone_normalized", conversation.customer_phone_normalized
                )
                state = values.get("state", conversation.state)
                if state in NON_TERMINAL_STATES and number_id and phone:
                    self._lock_open_conversation_key(number_id, phone)
                    self._check_no_open_conversation(
                        number_id,
                        phone,
                        conversation.company_id.id,
                        exclude_id=conversation.id,
                    )
        return super().write(values)

    @api.constrains("company_id", "number_id", "team_id")
    def _check_company_relations(self):
        for conversation in self:
            if (
                conversation.number_id.company_id != conversation.company_id
                or conversation.team_id.company_id != conversation.company_id
            ):
                raise AccessError(_("Conversation, number, and team must belong to one company."))

    def _eligible_online_users(self):
        self.ensure_one()
        number = self.number_id
        teams = number.primary_team_id | number.allowed_team_ids
        users = teams.member_ids | number.allowed_user_ids
        users -= number.denied_user_ids
        return users.filtered(
            lambda user: user.active
            and not user.share
            and user.im_status == "online"
            and number.user_can_access(user)
            and user.has_group("flousflow_whatsapp.group_whatsapp_agent")
        )

    def assign_available_agent(self):
        for conversation in self:
            if conversation.assigned_user_id or conversation.state not in {"new", "unassigned"}:
                continue
            now = fields.Datetime.now()
            # Working-hours routing: outside the number's effective
            # working hours the conversation is NOT assigned — it
            # waits in the queue (state "unassigned") with the flag
            # set, so an agent or supervisor can still claim it
            # manually, and the retry cron (cron_assign_unassigned)
            # assigns it when working hours resume. No calendar on
            # the number or its primary team means always on duty,
            # so existing numbers keep routing exactly as before.
            if not conversation.number_id.is_working_now(now):
                was_flagged = conversation.outside_working_hours
                conversation.write(
                    {"state": "unassigned", "outside_working_hours": True}
                )
                if not was_flagged:
                    conversation.message_post(
                        body=_(
                            "This conversation arrived outside the team's "
                            "working hours and is waiting in the queue. It "
                            "will be assigned automatically when working "
                            "hours resume."
                        )
                    )
                continue
            # Phase 5: assignment_mode=manual now has an effect. A number
            # configured for manual claim never auto-assigns: the
            # conversation stays unassigned until an agent claims it
            # (inbox / takeover), instead of silently behaving like the
            # automatic mode.
            if conversation.number_id.assignment_mode == "manual":
                conversation.state = "unassigned"
                continue
            candidates = conversation._eligible_online_users()
            if not candidates:
                conversation.state = "unassigned"
                continue
            counts = defaultdict(int)
            grouped = self._read_group(
                [
                    ("assigned_user_id", "in", candidates.ids),
                    ("state", "in", list(OPEN_WORKLOAD_STATES)),
                ],
                ["assigned_user_id"],
                ["__count"],
            )
            for assigned_user, count in grouped:
                if assigned_user:
                    counts[assigned_user.id] = count
            minimum = min(counts[user.id] for user in candidates)
            tied = candidates.filtered(lambda user: counts[user.id] == minimum).sorted("id")
            last_user = conversation.number_id.last_assigned_user_id
            if last_user in tied:
                position = tied.ids.index(last_user.id)
                chosen = tied[(position + 1) % len(tied)]
            else:
                chosen = tied[0]
            now = fields.Datetime.now()
            conversation.write(
                {
                    "assigned_user_id": chosen.id,
                    "assigned_at": now,
                    "assignment_release_at": False,
                    "outside_working_hours": False,
                    "state": "open",
                }
            )
            # Round 5 sudo audit (2026-11-24): the sudo() below is
            # intentional and safe. The number is admin-write-only for
            # agents/supervisors (ir.model.access.csv), but routing
            # (cron / connector / transfer) must still advance the
            # round-robin pointer. Only this one server-derived field
            # is written: ``chosen`` comes from _eligible_online_users()
            # (team membership + number access + agent group + online),
            # never from user input. The non-sudo conversation.write()
            # above already gates the caller: a user who may not write
            # this conversation fails before this line is reached.
            conversation.number_id.sudo().last_assigned_user_id = chosen
        return True

    @api.model
    def cron_assign_unassigned(self, limit=200):
        """Retry automatic assignment for queued conversations.

        This is what makes working-hours routing self-healing: a
        conversation that arrived outside working hours stays
        "unassigned" until this cron runs again inside working hours
        and assign_available_agent picks an online agent for it. It
        also retries conversations that found no online agent earlier.
        Bounded (default 200 rows) so the 5-minute cron stays cheap.
        """
        conversations = self.search(
            [("state", "in", ["new", "unassigned"])],
            limit=max(1, min(int(limit or 200), 1000)),
        )
        conversations.assign_available_agent()
        return len(conversations)

    @api.model
    def inbox_search_conversations(self, search="", offset=0, limit=50):
        """Server-side inbox search with pagination.

        Replaces the old client-side ``searchRead(..., limit=100)``:
        the inbox now asks the server for one page at a time, and the
        search runs on the server across the customer name, the phone
        number, the linked contact name, the conversation reference,
        and the text of the conversation's messages. Closed / spam /
        blocked conversations are never listed here (same scope as
        the old inbox). Record rules still apply: ``search`` only
        ever returns conversations the caller may read.

        Returns ``{"conversations": [...], "total": N, "offset": O,
        "limit": L, "has_more": bool}``; rows carry the same fields
        the inbox previously read with searchRead. ``limit`` is
        clamped to 1..100 (default 50).
        """
        from odoo.osv import expression

        try:
            limit = int(limit or 50)
        except (TypeError, ValueError):
            limit = 50
        limit = max(1, min(limit, 100))
        try:
            offset = max(0, int(offset or 0))
        except (TypeError, ValueError):
            offset = 0
        query = (search or "").strip()
        domain = [("state", "not in", ["closed", "spam", "blocked"])]
        if query:
            conditions = [
                [("customer_display_name", "ilike", query)],
                [("customer_phone_normalized", "ilike", query)],
                [("partner_id.name", "ilike", query)],
                [("name", "ilike", query)],
            ]
            digits = "".join(ch for ch in query if ch.isdigit())
            if digits and digits != query:
                conditions.append([("customer_phone_normalized", "ilike", digits)])
            # Message-body match: find the conversations whose
            # messages contain the text (bounded sub-search so one
            # broad query cannot scan the whole message table into
            # memory), then match those conversation ids.
            message_conversation_ids = (
                self.env["flousflow.whatsapp.message"]
                .search([("body", "ilike", query)], limit=500)
                .mapped("conversation_id")
                .ids
            )
            if message_conversation_ids:
                conditions.append(
                    [("id", "in", message_conversation_ids)]
                )
            domain = expression.AND([domain, expression.OR(conditions)])
        total = self.search_count(domain)
        records = self.search(
            domain, offset=offset, limit=limit, order="last_message_at desc, id desc"
        )
        rows = records.read(
            [
                "name",
                "customer_display_name",
                "partner_id",
                "customer_phone_normalized",
                "assigned_user_id",
                "state",
                "sla_state",
                "last_message_at",
                "number_id",
                "team_id",
                "lead_id",
            ]
        )
        return {
            "conversations": rows,
            "total": total,
            "offset": offset,
            "limit": limit,
            "has_more": offset + len(rows) < total,
        }

    @api.model
    def inbox_systray_unread(self, limit=20):
        """Unread summary for the topbar WhatsApp systray item.

        Systray badge + panel data (19.0.1.9.0), called from JS via
        ``orm.call`` with keyword arguments only, hence ``@api.model``
        (a non-ids first argument would otherwise be consumed as
        record ids by call_kw dispatch).

        Visibility is the inbox's own, enforced twice: the caller must
        belong to one of the four WhatsApp groups (anyone else gets
        ``has_access: False`` and no data at all — the model ACLs deny
        them reads anyway), and every query below runs as the caller,
        so the conversation record rules (authorized numbers for
        agents, supervised teams, company scope for executives) decide
        exactly which conversations exist for them. A user can never
        see or count a conversation they could not open in the inbox.

        ``unread_count`` is the shared team's read state (see the
        field's comment): inbound customer messages nobody on the team
        has opened yet. Returns ``{"has_access", "total_unread",
        "conversations", "inbox_action_id"}``; each conversation row
        carries the panel fields plus ``inbox_row`` — the same field
        set ``inbox_search_conversations`` returns — so the systray
        can hand the row straight to the inbox for preselection.
        ``limit`` is clamped to 1..50 (default 20).
        """
        user = self.env.user
        whatsapp_groups = (
            "flousflow_whatsapp.group_whatsapp_agent",
            "flousflow_whatsapp.group_whatsapp_supervisor",
            "flousflow_whatsapp.group_whatsapp_admin",
            "flousflow_whatsapp.group_whatsapp_executive",
        )
        has_access = any(user.has_group(group) for group in whatsapp_groups)
        inbox_action = self.env.ref("flousflow_whatsapp.action_whatsapp_inbox")
        result = {
            "has_access": has_access,
            "total_unread": 0,
            "conversations": [],
            "inbox_action_id": inbox_action.id,
        }
        if not has_access:
            return result
        try:
            limit = int(limit or 20)
        except (TypeError, ValueError):
            limit = 20
        limit = max(1, min(limit, 50))
        # Same scope as the inbox list: terminal conversations
        # (closed / spam / blocked) are never listed there either.
        domain = [
            ("state", "not in", ["closed", "spam", "blocked"]),
            ("unread_count", ">", 0),
        ]
        # One aggregated query for the badge total (all unread
        # conversations, not just the panel page). _read_group with
        # an empty groupby returns one tuple per aggregate.
        grouped = self._read_group(domain, [], ["unread_count:sum"])
        if grouped:
            result["total_unread"] = int(grouped[0][0] or 0)
        conversations = self.search(
            domain, order="last_message_at desc, id desc", limit=limit
        )
        if not conversations:
            return result
        # Latest inbound message per listed conversation, for the
        # panel snippet: one bounded query, newest first, stopping as
        # soon as every listed conversation has its snippet.
        latest_inbound = {}
        inbound_messages = self.env["flousflow.whatsapp.message"].search(
            [
                ("conversation_id", "in", conversations.ids),
                ("direction", "=", "inbound"),
            ],
            order="create_date desc, id desc",
        )
        for message in inbound_messages:
            if message.conversation_id.id not in latest_inbound:
                latest_inbound[message.conversation_id.id] = message
            if len(latest_inbound) == len(conversations):
                break
        inbox_rows = {
            row["id"]: row
            for row in conversations.read(
                [
                    "name",
                    "customer_display_name",
                    "partner_id",
                    "customer_phone_normalized",
                    "assigned_user_id",
                    "state",
                    "sla_state",
                    "last_message_at",
                    "number_id",
                    "team_id",
                    "lead_id",
                ]
            )
        }
        for conversation in conversations:
            message = latest_inbound.get(conversation.id)
            body = (message.body or "") if message else ""
            result["conversations"].append(
                {
                    "id": conversation.id,
                    "name": conversation.name,
                    "customer_name": (
                        conversation.partner_id.name
                        or conversation.customer_display_name
                        or conversation.customer_phone_normalized
                    ),
                    "customer_phone_normalized": (
                        conversation.customer_phone_normalized
                    ),
                    "unread_count": conversation.unread_count,
                    "last_message_at": conversation.last_message_at,
                    "snippet": body[:120],
                    "snippet_type": message.message_type if message else "text",
                    "snippet_at": message.create_date if message else False,
                    "inbox_row": inbox_rows.get(conversation.id),
                }
            )
        return result

    def is_within_service_window(self, now=None):
        """True when the last inbound customer message is under 24h old.

        WhatsApp only allows free-form replies inside the 24-hour
        customer-service window; outside it an approved template is
        required. No inbound message ever means no window was opened,
        so this returns False and callers must decide (queue_outbound
        still allows agent-initiated chats with no inbound yet and the
        gap is documented in phase5.md).
        """
        self.ensure_one()
        if not self.last_inbound_at:
            return False
        now = now or fields.Datetime.now()
        return (now - self.last_inbound_at).total_seconds() <= 24 * 60 * 60

    def _register_outbound_response(self, message):
        now = fields.Datetime.now()
        for conversation in self:
            values = {"last_message_at": now, "waiting_since": False, "response_due_at": False, "sla_state": "ok"}
            if not conversation.first_response_at:
                values["first_response_at"] = now
            conversation.write(values)
        return True

    @api.model
    def cron_update_sla(self, now=None):
        """Update SLA states for first replies AND follow-up replies.

        Phase 5 fix: the old query only handled conversations with
        ``first_response_at IS NULL``, so a late reply to a customer who
        wrote again after the first answer was never marked breached.
        ``response_due_at`` is (re-)armed on every inbound message by
        the connector ingest — first_response_minutes before the first
        reply, reply_response_minutes afterwards — so dropping the
        ``first_response_at IS NULL`` filter is enough to cover both
        cases without touching the first-response SLA. Rows with no
        ``response_due_at`` (already answered) are still untouched.
        The query is per conversation and joins only its own number, so
        SLA minutes and escalation never leak across companies.
        """
        now = now or fields.Datetime.now()
        warning_at = now + timedelta(minutes=1)
        self.flush_model(["response_due_at", "first_response_at", "state", "sla_state"])
        self.env.cr.execute(
            """
            WITH candidates AS (
                SELECT id,
                       CASE
                           WHEN response_due_at <= %s THEN 'breached'
                           WHEN response_due_at <= %s THEN 'warning'
                           ELSE 'ok'
                       END AS target_state
                  FROM flousflow_whatsapp_conversation
                 WHERE response_due_at IS NOT NULL
                   AND state NOT IN ('resolved', 'closed', 'spam', 'blocked')
                   AND sla_state IS DISTINCT FROM CASE
                           WHEN response_due_at <= %s THEN 'breached'
                           WHEN response_due_at <= %s THEN 'warning'
                           ELSE 'ok'
                       END
                 ORDER BY response_due_at, id
                 FOR UPDATE SKIP LOCKED
                 LIMIT 1000
            )
            UPDATE flousflow_whatsapp_conversation AS conversation
               SET sla_state = candidates.target_state,
                   write_uid = %s,
                   write_date = %s
              FROM candidates
             WHERE conversation.id = candidates.id
            RETURNING conversation.id
            """,
            [now, warning_at, now, warning_at, self.env.uid, now],
        )
        updated_ids = [row[0] for row in self.env.cr.fetchall()]
        if updated_ids:
            self.invalidate_model(["sla_state", "write_uid", "write_date"])
        # Phase 5: escalation_minutes (number setting) now has an effect.
        # A breached conversation whose deadline passed more than
        # escalation_minutes ago is escalated so a supervisor sees it.
        # Only states where an agent still owes a reply escalate;
        # waiting_customer never escalates (the customer owes the reply).
        self.env.cr.execute(
            """
            UPDATE flousflow_whatsapp_conversation AS conversation
               SET state = 'escalated',
                   write_uid = %s,
                   write_date = %s
              FROM flousflow_whatsapp_number AS number
             WHERE conversation.number_id = number.id
               AND conversation.state IN ('new', 'unassigned', 'open', 'waiting_internal')
               AND conversation.sla_state = 'breached'
               AND conversation.response_due_at IS NOT NULL
               AND conversation.response_due_at
                   + (number.escalation_minutes || ' minutes')::interval <= %s
            RETURNING conversation.id
            """,
            [self.env.uid, now, now],
        )
        escalated_ids = [row[0] for row in self.env.cr.fetchall()]
        if escalated_ids:
            self.invalidate_model(["state", "write_uid", "write_date"])
        return len(updated_ids)

    @api.model
    def update_non_online_grace(self, now=None):
        """Set/release the offline grace deadline for open conversations.

        Batch by user: prefetch each assigned user's presence once and write
        the affected conversations in two bulk updates instead of one write per
        record. This cron runs every minute, so it must stay cheap at scale.
        """
        now = now or fields.Datetime.now()
        conversations = self.search(
            [
                ("assigned_user_id", "!=", False),
                ("state", "in", list(OPEN_WORKLOAD_STATES)),
            ]
        )
        if not conversations:
            return True
        # Prefetch the effective presence of every assigned user in one go.
        statuses = {
            user.id: user.im_status for user in conversations.assigned_user_id
        }
        to_clear = self.browse()
        to_deadline = self.browse()
        for conversation in conversations:
            status = statuses.get(conversation.assigned_user_id.id, "offline")
            if status == "online":
                if conversation.assignment_release_at:
                    to_clear |= conversation
            elif not conversation.assignment_release_at:
                to_deadline |= conversation
        if to_clear:
            to_clear.write({"assignment_release_at": False})
        if to_deadline:
            to_deadline.write(
                {"assignment_release_at": now + timedelta(minutes=2)}
            )
        return True

    @api.model
    def process_non_online_grace(self, now=None):
        now = now or fields.Datetime.now()
        due = self.search(
            [
                ("assigned_user_id", "!=", False),
                ("assignment_release_at", "!=", False),
                ("assignment_release_at", "<=", now),
                ("state", "in", list(OPEN_WORKLOAD_STATES)),
            ]
        )
        for conversation in due:
            if conversation.assigned_user_id.im_status == "online":
                conversation.assignment_release_at = False
                continue
            previous_user = conversation.assigned_user_id
            active_locks = conversation.lock_ids.filtered(lambda lock: not lock.released_at)
            active_locks.sudo().write(
                {"released_at": now, "release_reason": "offline"}
            )
            self.env["flousflow.whatsapp.audit.event"].sudo().create(
                {
                    "company_id": conversation.company_id.id,
                    "event_type": "offline_reassignment",
                    "actor_user_id": previous_user.id,
                    "conversation_id": conversation.id,
                    "number_id": conversation.number_id.id,
                    "occurred_at": now,
                    "reason": "Assigned agent was not Online after the two-minute grace period.",
                }
            )
            conversation.write(
                {
                    "assigned_user_id": False,
                    "assigned_at": False,
                    "assignment_release_at": False,
                    "state": "unassigned",
                }
            )
            conversation.assign_available_agent()
        return True

    def unlink(self):
        if any(conversation.lock_ids for conversation in self) and not self.env.su:
            raise AccessError(_("Conversations with history cannot be deleted."))
        return super().unlink()
