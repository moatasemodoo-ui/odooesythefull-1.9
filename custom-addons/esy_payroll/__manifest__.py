# -*- coding: utf-8 -*-
{
    'name': 'الرواتب | OdooESY Payroll',
    'summary': 'مسيرات وكشوف رواتب شهرية شفافة: عقود، بدلات واستقطاعات '
               'ثابتة أو بنسب قابلة للضبط، وقيد محاسبي واحد متوازن لكل مسير',
    'description': 'إضافة رواتب أصلية خفيفة من تطوير OdooESY لأنظمة '
                   'Community: عقد راتب لكل موظف (راتب شهري + بدلات '
                   'واستقطاعات متكررة ثابتة أو بنسب يضبطها العميل — لا '
                   'توجد أي نسب قانونية مدمجة)، مسير شهري يولّد كشفًا '
                   'لكل عقد فعّال، اعتماد المسير ينشئ قيد يومية واحدًا '
                   'متوازنًا (مصروف الرواتب مقابل صافي المستحق '
                   'والاستقطاعات)، وكشف راتب PDF بالتخطيط الموحّد '
                   'لهوية OdooESY. لا تعتمد على الحضور أو الإجازات في '
                   'هذه النسخة: كل التعديلات تتم بسطور يدوية قبل الاعتماد.',
    'version': '19.0.1.0.0',
    'category': 'Human Resources/Payroll',
    'author': 'OdooESY',
    'website': 'https://odooesy.com',
    'license': 'LGPL-3',
    'depends': ['hr', 'account', 'mohammed_hr'],
    'data': [
        'security/security.xml',
        'security/ir.model.access.csv',
        'views/contract_views.xml',
        'views/run_views.xml',
        'views/payslip_views.xml',
        'views/res_company_views.xml',
        'report/payslip_report.xml',
        'views/menu.xml',
    ],
    'application': False,
    'installable': True,
}
