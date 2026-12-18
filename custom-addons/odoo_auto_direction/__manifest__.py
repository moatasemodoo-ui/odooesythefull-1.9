
{
    'name': 'Odoo Automatic RTL LTR',
    'version': '19.0.1.0.1',
    'website': 'https://odooesy.com',
    'category': 'Tools',
    'summary': 'Automatic interface direction based on user language',
    'description': 'Automatic interface direction based on user language',
    'author': 'Custom Development',
    'license': 'LGPL-3',
    'depends': ['web'],
    'assets': {
        'web.assets_backend': [
            'odoo_auto_direction/static/src/js/auto_direction.js',
            'odoo_auto_direction/static/src/scss/direction.scss',
        ],
    },
    'installable': True,
    'application': True,
}
