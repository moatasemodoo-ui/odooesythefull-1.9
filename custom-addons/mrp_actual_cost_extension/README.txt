MRP Actual Work Cost Extension - preliminary Odoo 19 Community addon

Purpose:
Adds read-only fields on manufacturing work orders:
- Actual Duration (Hours): workorder.duration minutes converted to hours.
- Actual Labor Cost: actual duration in hours multiplied by work center cost_per_hour.

This is a preliminary test addon and does not alter stock valuation, accounting journal entries,
standard manufacturing costing, BOMs, scrap accounting, or unbuild behavior.

Install:
1. Back up the database and test on a duplicate database first.
2. Copy this folder to an addons directory.
3. Restart Odoo with the addon directory available.
4. Enable developer mode, update the Apps list, search for the module and install.

Compatibility note:
Updated for the Odoo 19 Community source view external ID: mrp.mrp_production_workorder_form_view_inherit.
The labor rate uses the Odoo 19 costs_hour field (work order snapshot, falling back to work center).
Install as a Python addon through the addons path; the Apps > Import App wizard is intended for data-only apps and is not the normal installer for Python addons.
