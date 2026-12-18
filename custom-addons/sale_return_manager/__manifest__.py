{
    "name": "Sales Returns Manager",
    "version": "19.0.1.2.0",
    'author': 'OdooESY',
    'website': 'https://odooesy.com',
    "category": "Sales/Sales",
    "summary": "Process good, damaged, and exchange returns from sales orders and POS orders",
    'description': 'Process good, damaged, and exchange returns from sales orders and POS orders',
    "license": "LGPL-3",
    "depends": ["sale_stock", "account", "point_of_sale"],
    "data": [
        "data/sequence.xml",
        "security/ir.model.access.csv",
        "views/sale_return_views.xml",
        "report/sale_return_report.xml",
    ],
    "application": True,
    "installable": True,
}
