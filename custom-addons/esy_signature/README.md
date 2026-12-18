# ESY Electronic Signature

Own code for Odoo.Esy on Odoo 19 Community.

## What it does

- **Sale orders:** Odoo 19 Community `sale.order` already stores
  `signature` (Image), `signed_by` and `signed_on` (filled by the
  customer portal), and the quotation PDF already prints the signature
  block. This module only adds the backend side: a "Customer
  Signature" section on the order form (draw/load with the core
  `signature` widget), a Confirm Signature button (fills the signer
  name from the customer and the date if empty) and a Clear Signature
  button, plus a computed Signed / Unsigned state.
- **Sales contracts:** `esy.sale.contract` has no core signature, so
  the module adds `esy_signature` / `esy_signed_by` /
  `esy_signed_on` and the same state and buttons.

## Rules

- A cancelled order/contract cannot be signed.
- A confirmed order (or an active contract) cannot have its signature
  cleared: the signature stays as proof of what the customer signed.
  Only draft/sent orders and draft contracts can be cleared.

## Limits (honest)

- This is a captured signature image with signer name and date stored
  in Odoo. It is NOT a certified digital signature and NOT an
  external e-sign service (no cryptographic proof, no third-party
  verification, no signing link sent by email — the portal flow that
  already exists in core covers online signing).
- No signature block was added to the contract PDF: `esy.sale.contract`
  has no PDF report yet.

## Install

```
docker compose exec web odoo -c /etc/odoo/odoo.conf -d odoo-esy \
  -i esy_signature --stop-after-init \
  --db_host=db --db_user=odoo --db_password="$PW"
docker compose restart web
```
