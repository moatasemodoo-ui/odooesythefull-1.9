# Manufacturing Cost Control — Odoo 19 Community

## Included in this delivery
- Work-order standard and actual duration (hours).
- Standard and actual labor cost using the work center hourly rate.
- Time and labor-cost variance.
- Manufacturing-order cost summary.
- Estimated material cost (current product standard cost × planned component quantity).
- Actual consumed material valuation read from the stock moves' posted valuation (stock.move.value).
- Finished-goods valuation read from the stock moves' posted valuation.
- Scrap valuation analysis.
- Unbuild view showing the original consumed labor cost, which is not treated as recoverable.
- Dedicated analytical menus under Manufacturing.

## Accounting safety design
This module is analytical/read-only with respect to valuation:
- It does not create journal entries.
- It does not modify stock move valuations.
- It does not change AVCO/FIFO/standard costing configuration.
- It reads the valuation values that standard Odoo stock moves carry.

## Important limitations requiring validation on the target database
This is a source package for technical installation and UAT, not a certified production release.
The exact Odoo 19 Community build and installed modules may differ. Verify field names, access groups,
view compatibility, and stock valuation behavior on a duplicate/test database before production use.

The planned-material figure is an estimate based on the current product standard cost; it is not a
historical BOM cost snapshot. Actual material cost is derived from move valuations and can include
rounding/AVCO effects. The report's example figures (36.00, 129.30, 154.70 per unit) are reference
benchmarks and must be reproduced by setting the BOM quantities, work-center rates and operation
durations in the customer's database.

Unbuild returned-material value is computed from the unbuild's own return moves' posted valuation (the authoritative source; Odoo 19 note: valuation lives on stock.move.value — there is no valuation-layer model). The original labor amount is
shown separately to make clear that consumed labor is not physically recoverable. The stock return
valuation remains controlled by Odoo.

## Installation
1. Back up the database and filestore.
2. Copy `manufacturing_cost_control` into a directory in the Odoo server's `addons_path`.
3. Restart the Odoo service.
4. Update the Apps list and install **Manufacturing Cost Control**.
5. Run the UAT checklist below on a duplicate database.

A ZIP uploaded through the Odoo data-app importer is not a Python add-on installer.

## UAT checklist
1. Work order: compare planned minutes, recorded actual minutes and work-center hourly rate.
2. Manufacturing order: verify raw-material move valuations and finished-product move valuations.
3. Multi-level BOM: run PREP → ASSEMBLY → PACK and reconcile the three manufacturing orders.
4. Partial production: close a partial quantity and verify both resulting orders separately.
5. Scrap: validate a scrap move and compare displayed valuation with its stock move valuation.
6. Unbuild: confirm returned materials are valued by standard Odoo and labor remains consumed.
7. AVCO: reconcile the total stock valuation report with the Inventory Valuation journal.
8. Confirm that installing this module creates no journal entries and changes no stock valuation.

## Report reference values
The supplied case study lists work-center rates of 30, 45 and 25 currency units/hour and unit costs
of 36.00 (WIP-PAPER), 129.30 (WIP-BOOK) and 154.70 (FG-BOOK). Its stated operation durations are
60, 120 and 60 minutes per unit; validate the intended real-world per-unit durations before use,
because these durations produce unusually high unit costs.
