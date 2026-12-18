Automated test coverage IS included in this maintained OdooESY fork
(19.0.1.1.0): `test_manufacturing_cost_control.py` executes the
root README's UAT checklist as automated tests against the real
Odoo 19 Community build — work-order standard/actual/variance math
at the README rates (30/45/25 per hour), MO material estimate vs
actual move valuation, the multi-level case study (36.00 / 129.30 / 154.70),
partial production, scrap valuation vs move valuation, unbuild returned
material + non-recovered labor, and the safety invariant (reads
create no journal entries and no valuation layers).  UAT item 7
(AVCO vs the Inventory Valuation journal) remains a manual check —
it is core Odoo behaviour; this addon writes neither side of it.
