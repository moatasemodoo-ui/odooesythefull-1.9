{
    'name': 'FlousFlow - Representative Receipt Books',
    'version': '19.0.1.0.0',
    'website': 'https://odooesy.com',
    'category': 'Accounting',
    'summary': 'Sequential receipt number books for collection representatives',
    'description': 'Assigns controlled receipt number ranges to collection representatives.',
    'author': 'Custom',
    'license': 'LGPL-3',
    'depends': ['account', 'flousflow_accounting'],
    'data': [
        'security/ir.model.access.csv',
        'views/receipt_representative_views.xml',
        'views/account_payment_views.xml',
    ],
    'installable': True,
    'application': False,
}
