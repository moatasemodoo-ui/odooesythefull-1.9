# -*- coding: utf-8 -*-
{
    'name': 'المستندات | OdooESY Documents',
    'summary': 'إدارة ملفات ومستندات الشركة: مجلدات ووسوم وبحث وربط بالسجلات، '
               'مع عزل كامل بين الشركات',
    'description': 'تطبيق مستندات خفيف ومكتمل من تطوير OdooESY: مجلدات '
                   'هرمية ووسوم ملوّنة، رفع ملفات كسجلات مستندات، بحث '
                   'وفلاتر (حسب المجلد والوسم والمالك و«مستنداتي»)، ربط '
                   'اختياري بأي سجل في النظام (فاتورة، طلب بيع...)، '
                   'وصلاحيات على مستويين (مستخدم/مدير) مع قاعدة عزل '
                   'تمنع أي تسرّب بين الشركات. ملف واحد لكل مستند.',
    'version': '19.0.1.1.0',
    'category': 'Productivity',
    'author': 'OdooESY',
    'website': 'https://odooesy.com',
    'license': 'LGPL-3',
    'depends': ['base', 'web'],
    'data': [
        'security/security.xml',
        'security/ir.model.access.csv',
        'views/document_views.xml',
        'views/folder_views.xml',
        'views/tag_views.xml',
        'views/menu.xml',
    ],
    'application': True,
    'installable': True,
}
