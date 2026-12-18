# -*- coding: utf-8 -*-
import logging

from odoo import api, fields, models

_logger = logging.getLogger(__name__)


class CrmLead(models.Model):
    _inherit = 'crm.lead'

    # Marker posted as a hidden field by every public website form of
    # this module. A dedicated field is used because the UTM fields
    # (source_id / medium_id / campaign_id) are website-form
    # BLACKLISTED in core (ir.model.fields.website_form_blacklisted),
    # so the public form controller silently drops them.
    esy_website_request = fields.Boolean(
        string='Website Request',
        default=False,
        index=True,
        help='This lead was sent from one of the public website '
             'forms (demo request or contact).',
    )

    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        # Website requests get (a) the «طلبات الموقع» UTM source
        # stamped server-side (the form itself cannot post it — see
        # the field note above) and (b) a notification activity, so
        # the request is actually seen. Before this, website leads
        # landed silently in the general CRM flow (owner complaint
        # 2026-11-30: «طلبات الموقع ما ظهرت»). Notification problems
        # must never break lead creation, hence the guarded block.
        try:
            website_leads = records.filtered('esy_website_request')
            if website_leads:
                source = self.env.ref(
                    'odoo_esy_website.source_website_requests',
                    raise_if_not_found=False,
                )
                if source:
                    unstamped = website_leads.filtered(
                        lambda lead: not lead.source_id
                    )
                    if unstamped:
                        unstamped.write({'source_id': source.id})
                assignee = self._esy_website_requests_assignee()
                for lead in website_leads:
                    lead.activity_schedule(
                        'mail.mail_activity_data_todo',
                        user_id=assignee.id,
                        summary='طلب جديد من الموقع',
                        note='وصل هذا الطلب من نماذج موقع Odoo.ESY. '
                             'راجعه وتواصل مع العميل.',
                    )
        except Exception:
            _logger.exception(
                'odoo_esy_website: could not stamp/notify the '
                'website request lead'
            )
        return records

    def _esy_website_requests_assignee(self):
        """Who gets notified about a new website request.

        The user chosen in the website settings wins; otherwise the
        first active Administration user (on odoo2 that is the
        owner's own account); otherwise the current user.
        """
        param = self.env['ir.config_parameter'].sudo().get_param(
            'esy_website.requests_notify_user_id'
        )
        if param and str(param).isdigit():
            user = self.env['res.users'].browse(int(param)).exists()
            if user and user.active:
                return user
        system_group = self.env.ref('base.group_system')
        user = self.env['res.users'].search(
            [
                ('group_ids', 'in', system_group.id),
                ('active', '=', True),
                ('id', '!=', 1),  # never the __system__ account
            ],
            order='id',
            limit=1,
        )
        return user or self.env.user
