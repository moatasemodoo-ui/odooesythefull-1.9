{
    'name': 'Warehouse Physical Count',
    'version': '19.0.1.1.0',
    'website': 'https://odooesy.com',
    'category': 'Inventory/Inventory',
    'summary': 'Physical inventory count by warehouse (unified with stock_inventory_count_pro)',
    'description': 'Physical inventory count by warehouse (unified with stock_inventory_count_pro)',
    'author': 'Custom',
    'license': 'LGPL-3',
    'depends': ['stock'],
    'data': [
        'security/ir.model.access.csv',
        'views/warehouse_count_views.xml',
        'views/warehouse_count_report_template.xml',
        'views/warehouse_count_report_action.xml',
    ],
    'application': True,
    'installable': True,
}
