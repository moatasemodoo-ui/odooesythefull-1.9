# FlousFlow - Representative Receipt Books (Odoo 19)

This addon adds a collection-representative setup and a manually entered receipt number on incoming customer payments.

## Behavior
- Create a representative in Accounting configuration and define the allowed receipt-number range (`start_number` to `end_number`).
- Select that representative on an incoming customer payment and type the receipt number yourself.
- The receipt number is required only when a representative is selected.
- Posting is blocked if the number is missing, outside the configured range, or already used by that representative.
- If no representative is selected, the receipt number remains optional.
- The representative and receipt number become read-only after posting.
- Numbers are not generated automatically and are not advanced automatically.

## Installation
1. Back up the database.
2. Copy the `flousflow_receipt_books` folder into the custom addons directory.
3. Restart Odoo, update the Apps list, and install **FlousFlow - Representative Receipt Books**.
4. Test first on a database backup.

## Notes
- This addon depends on the technical module `flousflow_accounting` as well as `account`.
- Duplicate protection is enforced by a PostgreSQL partial unique index for representative/receipt-number pairs.
- The inherited payment form view uses `account.view_account_payment_form`; verify the view is available in the target database before production deployment.
