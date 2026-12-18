{
    'name': 'Mohammed Home Launcher',
    'version': '19.0.2.0.3',
    'website': 'https://odooesy.com',
    'category': 'Productivity',
    'summary': 'Professional application launcher for Mohammed Accounting',
    'description': 'Professional application launcher for Mohammed Accounting',
    'author': 'Mohammed',
    'license': 'LGPL-3',
    'depends': ['web'],
    'data': [
        'views/home_launcher_menu.xml',
    ],
    'assets': {
        'web.assets_backend': [
            'mohammed_home_launcher/static/src/scss/home_launcher.scss',
            'mohammed_home_launcher/static/src/js/home_launcher.js',
            'mohammed_home_launcher/static/src/xml/home_launcher.xml',
        ],
    },
    'installable': True,
    'application': True,
}