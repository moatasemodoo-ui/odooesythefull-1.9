# -*- coding: utf-8 -*-
{
    'name': 'مركز التقارير | OdooESY Reports Hub',
    'summary': 'شاشة واحدة تجمع تقارير كل قطاعات النظام في مكان واحد، '
               'مجموعة بحسب القطاع، وتفتح كل بطاقة التقرير الأصلي كما هو',
    'description': 'مركز تقارير موحّد من تطوير OdooESY: سجلّ إدخالات يربط '
                   'بالتقارير الموجودة أصلًا في النظام (محاسبة، مخزون، مزرعة، '
                   'منجرة، سوبر ماركت، رواتب...) دون أي محرك تقارير موازٍ. '
                   'كل مستخدم يرى فقط التقارير التي يملك أصلًا حق الوصول '
                   'إليها، ولا تظهر قطاعات الوحدات غير المركّبة. يشمل إجراءً '
                   'محفوظًا جاهزًا لتقرير حركة مخزون المزرعة مبنيًا على '
                   'سجل حركات المخزون الأساسي ومقصورًا على مواقع المزرعة.',
    'version': '19.0.1.1.0',
    'category': 'Productivity',
    'author': 'OdooESY',
    'website': 'https://odooesy.com',
    'license': 'LGPL-3',
    'depends': ['base', 'web', 'odoo_esy_brand'],
    'data': [
        'security/ir.model.access.csv',
        'data/seed.xml',
        'views/hub_views.xml',
        'views/admin_views.xml',
        'views/menu.xml',
    ],
    'post_init_hook': 'post_init_hook',
    'application': True,
    'installable': True,
    'web_icon': 'esy_reports_hub,static/description/icon.png',
}
