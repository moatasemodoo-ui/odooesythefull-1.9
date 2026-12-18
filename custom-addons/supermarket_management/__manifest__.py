# -*- coding: utf-8 -*-
{
    'name': 'إدارة السوبر ماركت',
    'summary': 'إدارة السوبر ماركت والبقالات: وضع بقالة بسيط، دفتر ديون '
               'بتذكير واتساب، صلاحية وتلف، تحديث أسعار بمنطقتين، '
               'وربح مخفي برقم سري',
    'description': 'طبقة إدارة للسوبر ماركت والبقالات فوق وحدات Odoo '
                   'الأساسية (نقاط البيع والمخزون والمشتريات والمحاسبة) '
                   'دون إعادة اختراعها، مصممة من بحث سوق اليمن والمنطقة: '
                   'وضع بقالة فائق البساطة (بيع + مخزون + ديون) يتدرج إلى '
                   'وضع سوبر ماركت كامل فوق نفس البيانات، دفتر ديون '
                   'بحد ائتمان وتقادم وتذكير واتساب بضغطة واحدة، لوحة '
                   'قرب انتهاء الصلاحية فوق دفعات FEFO الأساسية، سجل تلف '
                   'وهالك بحركات إتلاف حقيقية، تحديث أسعار جماعي من '
                   'فاتورة المورد بهامش لكل فئة وبقائمتي أسعار لمنطقتي '
                   'الصرف (صنعاء/عدن)، ملصقات أسعار للرفوف، اقتراحات '
                   'شراء تُنشئ طلبات مسودة، ولوحة مالك تخفي الربح خلف '
                   'رقم سري PIN.',
    'version': '19.0.1.5.0',
    'category': 'Services',
    'author': 'OdooESY',
    'website': 'https://odooesy.com',
    'license': 'LGPL-3',
    'depends': [
        'base', 'stock', 'purchase', 'sale_management', 'account',
        'point_of_sale', 'product_expiry',
    ],
    'data': [
        'security/groups.xml',
        'security/ir.model.access.csv',
        'security/rules.xml',
        'data/data.xml',
        'wizard/price_update_wizard_views.xml',
        'views/dashboard_views.xml',
        'views/expiry_views.xml',
        'views/receipt_expiry_views.xml',
        'views/waste_views.xml',
        'views/scrap_action_views.xml',
        'views/partner_views.xml',
        'views/product_views.xml',
        'views/company_views.xml',
        'views/order_button_views.xml',
        'report/label_report.xml',
        'views/menu.xml',
    ],
    'post_init_hook': '_post_init_apply_store_profile',
    'application': True,
    'installable': True,
    'web_icon': 'supermarket_management,static/description/icon.png',
}
