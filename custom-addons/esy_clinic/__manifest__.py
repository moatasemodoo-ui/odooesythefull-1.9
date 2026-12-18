# -*- coding: utf-8 -*-
{
    'name': 'إدارة العيادة | OdooESY Clinic Management',
    'summary': 'إدارة مواعيد العيادة في OdooESY: المرضى والأطباء '
               'والمواعيد مع منع تعارض مواعيد الطبيب',
    'description': 'وحدة إدارة العيادة من تطوير OdooESY: سجلات المرضى '
                   'والأطباء، وحجز المواعيد وتعديلها وحذفها من شاشة '
                   'الاستقبال، مع بحث وتصفية باسم المريض، وحالات موعد '
                   'منظمة (محجوز/مؤكد/مكتمل/ملغي)، وقيد صلب يمنع '
                   'تداخل موعدين للطبيب نفسه.',
    'version': '19.0.6.0.0',
    'category': 'Healthcare',
    'author': 'OdooESY',
    'website': 'https://odooesy.com',
    'license': 'LGPL-3',
    'depends': ['base', 'web', 'account', 'website', 'esy_reports_hub'],
    'data': [
        'security/groups.xml',
        'security/ir.model.access.csv',
        'data/sequence.xml',
        'data/seed.xml',
        'data/clinic_cron.xml',
        'data/clinic_hub_entries.xml',
        'views/clinic_appointment_views.xml',
        'views/clinic_patient_views.xml',
        'views/clinic_doctor_views.xml',
        'views/clinic_schedule_views.xml',
        'views/clinic_visit_views.xml',
        'views/clinic_prescription_views.xml',
        'views/clinic_service_views.xml',
        'views/clinic_settings_views.xml',
        'views/clinic_reports_views.xml',
        'views/booking_templates.xml',
        'reports/report_queue_ticket.xml',
        'reports/report_prescription.xml',
        'views/menu.xml',
    ],
    'application': True,
    'installable': True,
    'web_icon': 'esy_clinic,static/description/icon.png',
}
