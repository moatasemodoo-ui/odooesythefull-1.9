# ESY Sales Contracts (`esy_sale_contract`)

General sales contracts for Odoo.Esy (Odoo 19 Community).

## What was checked first

- **No general contract model exists in this repo.** A grep over all
  custom addons for `contract` finds only `real.estate.contract`
  (`construction_real_estate/models/property_contract.py`), which is
  property-specific: it requires a real-estate unit/project, has
  rent/sale/construction types, and drives unit availability. It
  cannot serve general sales and was left untouched.
- **No Odoo core source is in this working copy** (only
  `odoo-dev/custom-addons`), so the native-model question was decided
  from the product facts, not from core files: Odoo 19 Community
  `sale` has no general contract model; recurring/subscription
  contracts live in Enterprise `sale_subscription`, which is not
  part of this Community product. Nothing was therefore extended
  by inheritance — there is nothing native to extend.

## Why a new small addon (and not an existing one)

- `sale_return_manager` / `sale_stock_by_warehouse` are narrow,
  single-purpose sales addons (returns, stock-by-warehouse);
  stuffing a contract lifecycle into either would mix concerns.
- `flousflow_accounting` is accounting, not sales.
- A new addon keeps the contract model, its security, its sequence
  and its cron independently installable / removable.

## Why `esy.sale.contract`, not `sale.contract`

`sale.contract` is the technical name of the OCA `sale_contract`
module. Reusing it would collide if that module is ever installed.
The `esy.` prefix follows the product naming already used here
(`odoo_esy_brand`) and keeps the model unambiguously ours.

## Model

`esy.sale.contract` (`models/esy_sale_contract.py`), chatter-enabled:

| Field | Meaning |
|---|---|
| `name` | Contract number, sequence `SC/YYYY/00001` (`esy.sale.contract`), unique per company |
| `partner_id` | Customer (`res.partner`, required) |
| `company_id` / `currency_id` | Multi-company; currency follows the company |
| `user_id` | Salesperson |
| `contract_type` | Sales / Service / Supply-Framework / Maintenance |
| `date_start` / `date_end` | Duration; end date optional (open-ended contract) |
| `state` | Draft / Active / Expired / Cancelled |
| `line_ids` | Contract lines (`esy.sale.contract.line`): product, description, quantity, unit price, computed subtotal |
| `amount_total` | Contract value = computed sum of lines |
| `amount_invoiced` / `amount_remaining` | Computed from invoices of the linked orders |
| `order_ids` | Quotations/orders via `sale.order.contract_id` |
| `invoice_ids` | Customer invoices (`account.move`, out_invoice/out_refund, not cancelled) reached through the linked orders |
| `terms` / `notes` | Terms and conditions (text) and notes (HTML) |

Rules: end date must be after start date; line quantity > 0,
unit price >= 0; activation requires at least one line and a
positive value; only draft → active, active → expired,
draft/active → cancelled, cancelled → draft. A daily cron
(`data/cron.xml`, `_cron_mark_expired`) marks active contracts
whose end date has passed as Expired; open-ended contracts are
never expired by the cron.

## Links to quotations / invoices

- `sale.order.contract_id` (`models/sale_order.py`) links any
  quotation/order to a contract (field added to the sale order
  form, limited to contracts of the same customer). Invoices are
  reached through those orders (`order.invoice_ids`).
- **Create Quotation** on an active contract builds a `sale.order`
  from the contract lines. There is deliberately **no**
  direct "create invoice from contract" button: in Odoo, invoices
  are created from a confirmed sale order, so the contract →
  quotation → order → invoice chain is kept intact.
- `res.partner` gets `contract_ids` / `contract_count` and a
  "Sales Contracts" tab on the customer form.

## UI, menu, security

- Views: list (badge state, muted expired/cancelled), search
  (state filters, group by status/customer/type), form with
  statusbar, stat buttons (orders, invoices), notebook pages
  (lines / terms / linked documents), chatter.
- Menu: **Sales → Sales Contracts** (`sale.sale_menu_root`,
  sequence 80, same parent/group pattern as
  `sale_return_manager`).
- Access: Salesman (`sales_team.group_sale_salesman`) read/write/
  create, no delete; Sales Manager (`sales_team.group_sale_manager`)
  full incl. delete — for both contract and lines.
- Multi-company record rules (`security/security.xml`) restrict
  both models to the user's allowed companies.

## Translation

`i18n/ar.po` covers the model/field labels, states, buttons and
user-facing error messages in Arabic; English is the source
language (`_()` strings).

## What was NOT done

- No change to `real.estate.contract`, to any existing sales
  addon, or to Odoo core.
- No PDF report (per project-owner instruction: report as text only).
- No live Odoo run: only static checks (see below).
