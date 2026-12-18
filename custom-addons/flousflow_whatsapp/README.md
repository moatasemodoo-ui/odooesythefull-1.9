# Flous Flow WhatsApp

A self-contained **Odoo 19 Community** suite: a presence-aware shared WhatsApp
inbox with CRM, Sales and Accounting bridges, all in **one module**.

Formerly three modules (`flousflow_whatsapp_crm`, `flousflow_whatsapp_sale`,
`flousflow_whatsapp_account`), merged into a single standalone addon.

## Features

- **Shared team inbox** (OWL) with real-time bus updates and a fallback poller
- **Numbers & teams**: multi-company WhatsApp numbers, direct allow/deny rules,
  team members and supervisors, QR-pairing flow with live status
- **Routing & SLA**: least-open + round-robin assignment, online/away/busy
  awareness, first-response and reply SLAs with breach tracking
- **Conversation locking**: lease-based write locks with heartbeat, supervisor
  takeover, offline release and external-reply detection
- **CRM handoff**: create leads from conversations with safe partner resolution
  (no guessing on conflicting phone/email), advisory-locked de-duplication
- **Sales bridge**: send quotation PDFs from the inbox or the sale order form
- **Accounting bridge**: send customer/vendor statements as PDFs (self-contained
  statement engine + QWeb report — no third-party report addon required)
- **Connector API**: HMAC-SHA256 signed webhooks (timestamp window + nonce
  replay protection), outbox claiming, receipts, media policy validated on real
  file signatures (blocks disguised video)

## Dependencies

Odoo core only: `base`, `mail`, `bus`, `contacts`, `crm`, `hr`, `sale`,
`account`, `web`.

## Installation

Copy the `flousflow_whatsapp` folder into your Odoo addons path, update the
addons path in your Odoo configuration and install the addon:

```bash
# typical local install (adapt to your environment)
odoo-bin -i flousflow_whatsapp -d <database> --stop-after-init
```

## External Connector Service

This module does **not** talk to WhatsApp directly, and it never calls the
connector. The direction is the opposite: the companion QR-based connector
service calls **Odoo** — this module's signed HTTP API at
`/flousflow/whatsapp/v1/*` (events, outbox claim/ack, session status).
There is no connector URL setting in Odoo and no port 3100 listener to
call: the connector's own address (default `http://127.0.0.1:3100` in its
own configuration) is configured on the connector side, together with
the Odoo address it must call (from Odoo's base URL). A previous
`connector_url` setting was removed in 19.0.1.3.0 because no code ever
read it.

The ready-to-run connector lives in its own repository:

```
https://github.com/FlousFlow/flousflow_whatsapp_connector
```

It is a Node.js / Baileys gateway that pairs numbers via QR, bridges messages,
applies ban-avoidance (rate limits, 24-hour window) and **automatically updates
the WhatsApp client library**. A unified `docker-compose.yml` there brings up
Odoo 19 + this module + the connector with one command.

Set the shared secret on the Odoo server environment:

```
FLOUSFLOW_WHATSAPP_CONNECTOR_SECRET=<strong-random-secret>
```

Without it, all connector endpoints return `503 connector_unconfigured`.

### Connector stability & WhatsApp ban avoidance

The WhatsApp connection lives in the **external connector service**, not in
this Odoo module. To avoid number bans and service interruptions the connector
**must**:

- **Keep its WhatsApp client library up to date** (Baileys / whatsapp-web.js /
  equivalent). WhatsApp frequently changes its protocol; outdated libraries are
  a leading cause of bans and disconnections. The connector should have an
  automatic dependency update pipeline and a restart-on-update policy.
- **Reuse one persistent session** — do not log in repeatedly. Generate a QR
  once, persist the credentials, and reconnect on network loss.
- **Respect WhatsApp rate limits** — introduce a delay between outbound
  messages and never burst large batches from one number.
- **Respect the 24h customer-service window** — only message customers who have
  recently written, or via an approved message template.
- **Gracefully degrade** — report `reconnect` / `error` states to this module
  through the session status endpoint instead of silently stopping, so agents
  see the number state and the module can hold outbound messages.
- **Warm up new numbers** — avoid immediately sending bulk content from a
  freshly paired number.

## Message Templates (internal engine)

`flousflow.whatsapp.template` / `flousflow.whatsapp.template.rule` are the
module's own template engine (adapted from `whatsapp_connector`, LGPL-3;
the originals stay there as reference). A rule binds any business model
(`sale.order`, `account.move`, ...) to an approved template and,
optionally, to a PDF report, so the inbox sends the same quotation /
statement / invoice record Sales and Accounting use.

WhatsApp only allows free-form replies inside the 24-hour
customer-service window opened by the customer's last inbound message.
Outside that window only an approved template may be queued
(`queue_outbound` rejects free-form messages; templates are queued via
the template's `send_to_conversation`). The Meta Cloud API path
(`flousflow_whatsapp_meta`) does not send templates yet.

- `auth="public"` API routes are protected by HMAC signatures, a 5-minute
  timestamp window, and one-time nonces stored in the database.
- Media is validated by magic bytes (WebM/MP4 container inspection), not just
  the declared MIME type. Video is blocked.
- Record rules enforce multi-company isolation and per-number team access;
  audit events are immutable.
- Odoo 19 privileges: `Agent`, `Supervisor`, `Administrator`, `Executive`.

## Tests

```bash
# adapt the addons path and database to your environment
odoo-bin --http-port=8071 --test-enable -i flousflow_whatsapp -d <test_db> --stop-after-init
```

Note: the `test_connector_http` HttpCase suite needs a running HTTP server and
is intended to be run with the server up (`--http-port` without
`--stop-after-init`), or it reports 404 route-not-found.

## Configuration

- `WhatsApp > Configuration > Numbers/Teams`
- `Settings > WhatsApp CRM`: global attachment cap (MB)
- `WhatsApp > Configuration > Message Templates / Template Rules`: approved templates and per-model rules (optional PDF report per rule)

## Manual Test Checklist

- [ ] Module installs without errors
- [ ] Create a number → QR state → connector reports `connected`
- [ ] Send a signed event → conversation created & routed to the least-busy online agent
- [ ] Two agents: only the assigned agent can reply; others see read-only
- [ ] Supervisor takeover works and is audited
- [ ] Send a quotation PDF (sale order) → message queued with document
- [ ] Generate a partner statement → PDF preview and send via WhatsApp
- [ ] Offline agent conversations reassign after the grace period
