# -*- coding: utf-8 -*-
{
    "name": "OdooESY Helpdesk",
    "summary": "Helpdesk tickets from WhatsApp conversations, with SLA "
               "policies and WhatsApp CSAT ratings",
    "description": """
OdooESY Helpdesk (Phase 3B)
===========================

Ticketises WhatsApp conversations from ``flousflow_whatsapp``:

* lightweight ticket model with stages (New / In Progress /
  Waiting / Done), priorities and assignment to the WhatsApp teams;
* SLA policies — first-response and resolution targets per priority —
  with computed deadlines and live breach flags;
* one click "Create Ticket" on the conversation form;
* CSAT: closing a ticket sends a 1–5 rating request through the
  existing WhatsApp path (inside the 24-hour service window), and the
  customer's numeric reply is captured by a hook on the existing
  inbound handler; a manual "Record Rating" wizard is the fallback.
""",
    "author": "OdooESY",
    "website": "https://odooesy.com",
    "category": "Services/Helpdesk",
    "version": "19.0.1.0.0",
    "license": "LGPL-3",
    "depends": ["flousflow_whatsapp", "crm"],
    "data": [
        "security/ir.model.access.csv",
        "data/helpdesk_data.xml",
        "views/stage_views.xml",
        "views/sla_policy_views.xml",
        "views/ticket_views.xml",
        "views/conversation_views.xml",
        "wizard/csat_wizard_views.xml",
        "views/menus.xml",
    ],
    "installable": True,
    "application": True,
}
