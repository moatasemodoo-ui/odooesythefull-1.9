# FlousFlow Obligations — Odoo 19 Community

## Included
- Multi-company obligations with company record rules.
- Categories for residency, passport, work permit, insurance, licenses, rent, subscriptions, government fees and other expenses.
- Manual payments and manual fines; fines affect totals only after explicit approval.
- Daily reminders at 30 days, 7 days, due date and while overdue.
- Odoo activities/chatter plus optional WhatsApp webhook notifications.
- Optional link to an existing accounting journal entry. No automatic journal entries are created.

## Install
1. Copy `flousflow_obligations` into an addons directory included in `addons_path`.
2. Restart Odoo.
3. Update Apps List, search **FlousFlow Obligations**, install.
4. Configure the WhatsApp webhook under Settings → FlousFlow Obligations.
5. Create an obligation, confirm it, assign a responsible user and enter a WhatsApp number in international format.

## WhatsApp webhook contract
The configured endpoint receives an HTTPS JSON POST:
`{"to":"9677...","message":"...","company":"...","reference":"OBL/..."}`
If a token is configured, the request includes `Authorization: Bearer <token>`.
The endpoint/provider must be implemented and tested for the user's actual WhatsApp connector. This module does not assume Meta Cloud API or Baileys credentials.

## Important accounting boundary
Payment entries in this first release are operational tracking records, not `account.payment` records and do not post journal entries. `account_move_id` is a link to an existing accounting document. This avoids unapproved or duplicate accounting postings. A later accounting integration can add journal-backed payments with a selected journal and reconciliation workflow.

## Before production
Test company isolation with two users/two companies, cron delivery, gateway authentication, backup/restore and payment/fine approval workflows on a staging database.
