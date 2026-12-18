# -*- coding: utf-8 -*-
{
    'name': 'إدارة المزرعة',
    'summary': 'إدارة مزارع الدواجن: العنابر والدفعات والسجل اليومي والتحصينات والتكاليف والمبيعات',
    'description': 'إدارة متكاملة لمزارع الدجاج اللاحم والبيّاض: عنابر ودفعات كمراكز تكلفة، '
                   'سجل يومي (نافق، علف، ماء، حرارة، بيض) يخصم من المخزون فعليًا، برامج تحصين '
                   'يمنية مجدولة من تاريخ التسكين مع قائمة مستحقات، وزنات ومؤشرات أداء '
                   '(معدل التحويل FCR ومؤشر الكفاءة EPEF ونسبة الإنتاج اليومي)، بيع حي جزئي '
                   'بالكيلو وبيع البيض بالطبق، وتكلفة وربح كل دفعة مع تقرير مطبوع.',
    'version': '19.0.2.2.0',
    'category': 'Services',
    'author': 'OdooESY',
    'website': 'https://odooesy.com',
    'license': 'LGPL-3',
    'depends': ['base', 'stock', 'purchase', 'sale_management', 'account',
                'point_of_sale'],
    'data': [
        'security/groups.xml',
        'security/ir.model.access.csv',
        'security/rules.xml',
        'data/data.xml',
        'wizard/poultry_sale_wizard_views.xml',
        'wizard/poultry_feed_forecast_views.xml',
        'views/poultry_settings_views.xml',
        'views/poultry_product_views.xml',
        'views/poultry_showroom_transfer_views.xml',
        'views/house_views.xml',
        'views/flock_views.xml',
        'views/daily_log_views.xml',
        'views/vaccination_views.xml',
        'views/weighing_views.xml',
        'views/program_views.xml',
        'views/dashboard_views.xml',
        'report/report.xml',
        'views/poultry_distributor_views.xml',
        'views/menu.xml',
    ],
    'application': True,
    'installable': True,
    'web_icon': 'poultry_farm,static/description/icon.png',
}
