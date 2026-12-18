{
    "name": "Manufacturing Cost Control",
    "version": "19.0.1.2.0",
    "category": "Manufacturing/Manufacturing",
    "summary": "Manufacturing cost analysis, actual labor, material variance and valuation audit",
    "description": '''
Manufacturing Cost Control for Odoo 19 Community.
Adds non-posting analytical cost controls for multi-level manufacturing:
actual and standard work-center labor, material valuation analysis,
scrap and unbuild analysis, and manufacturing cost reports.
Analytical fields never post; scrap journal entries are core
stock_account postings enabled by the scrap-location setup below.

Maintained OdooESY fork (19.0.1.2.0), original delivery by "Custom":
Odoo 19 audit applied: direct field access; all valuation reads
re-pointed from stock.valuation.layer (removed in Odoo 19 — the
shipped code would raise KeyError) to stock.move.value; the scrap
valuation now reads the scrap's real moves (it was permanently
0.0 against a field Odoo 19 does not have); unbuild returned
material computed from the unbuild's own return moves instead of
a hardcoded 0.0; the analysis form's invalid standalone label
fixed; cost summary added to the standard MO and WO forms; full
Arabic translations; automated test suite executing the README
UAT checklist. 19.0.1.2.0 (item 7, scrap and manufacturing
waste): scrap reason required + seeded Arabic reason tags; dedicated
inventory-loss account 610100 wired to the scrap location so a
real-time scrap posts Dr loss / Cr stock valuation (before: no
journal at all); scrap cost + journal on standard scrap screens;
by-products/finished valuation, scrap qty/cost, net cost and net
unit cost on the MO; work-order scrap qty/cost; by-products and
multi-location groups implied for managers (they had no users).
    ''',
    "author": "Custom",
    "license": "LGPL-3",
    "depends": ["mrp", "stock", "account", "stock_account"],
    "data": [
        "security/ir.model.access.csv",
        "data/scrap_data.xml",
        "views/manufacturing_cost_views.xml",
        "views/manufacturing_cost_menus.xml",
        "views/manufacturing_cost_form_inherits.xml",
    ],
    "post_init_hook": "post_init_hook",
    "installable": True,
    "application": True,
}
