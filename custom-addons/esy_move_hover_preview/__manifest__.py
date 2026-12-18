{
    'name': 'ESY Move Hover Preview',
    'version': '19.0.1.1.0',
    'category': 'Accounting',
    'summary': 'Hover preview of the journal entry beside the Credit column',
    'author': 'FlousFlow',
    'license': 'LGPL-3',
    'depends': ['account'],
    'data': ['views/account_move_views.xml'],
    'assets': {
        'web.assets_backend': [
            'esy_move_hover_preview/static/src/js/move_preview.js',
            'esy_move_hover_preview/static/src/xml/move_preview.xml',
            'esy_move_hover_preview/static/src/scss/move_preview.scss',
        ],
    },
    'installable': True,
}
