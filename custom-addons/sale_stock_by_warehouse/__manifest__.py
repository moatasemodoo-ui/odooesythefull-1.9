{
    "name": "Sale Stock By Warehouse",
    "version": "19.0.1.0.0",
    'author': 'OdooESY',
    'website': 'https://odooesy.com',
    "category": "Sales/Sales",
    "summary": "Show product stock by warehouse from sales order lines",
    'description': 'Show product stock by warehouse from sales order lines',
    "depends": ["sale_stock"],
    "data": [
        "security/ir.model.access.csv",
        "wizard/stock_warehouse_wizard_views.xml",
        "views/sale_order_views.xml",
    ],
    "license": "LGPL-3",
    "installable": True,
    "application": False,
}
