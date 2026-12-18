# -*- coding: utf-8 -*-
from odoo import models

# Arabic display names for our custom apps (owner request 2026-12-11:
# «ليش انجليزي» on the package picker). Module shortdesc values come
# from each manifest's English `name`; most custom modules carry no
# Arabic translation for it, so the picker showed English tags in an
# Arabic panel. This map is the contained fix inside the manager
# (installed on the control DB only); the long-term sweep is adding
# shortdesc translations to each module's own i18n.
ARABIC_APP_NAMES = {
    "carpentry_workshop": "المنجرة والأثاث",
    "construction_real_estate": "المقاولات والعقارات",
    "esy_admin_tools": "أدوات الإدارة والنسخ الاحتياطي",
    "esy_ai_assistant": "المساعد الذكي",
    "esy_approvals": "الموافقات",
    "esy_bill_ocr": "قراءة فواتير الموردين بالذكاء الاصطناعي",
    "esy_clinic": "إدارة العيادة",
    "esy_dashboard": "لوحة المؤشرات التنفيذية",
    "esy_documents": "المستندات",
    "esy_helpdesk": "مكتب المساعدة",
    "esy_payroll": "الرواتب",
    "esy_pos_receipt": "إيصالات نقطة البيع",
    "esy_reports_hub": "مركز التقارير",
    "esy_saas_agent": "وكيل SaaS داخل المستأجر",
    "esy_saas_billing": "فوترة الاشتراكات",
    "esy_saas_manager": "لوحة إدارة SaaS",
    "esy_sale_contract": "عقود البيع",
    "esy_signature": "التوقيع الإلكتروني",
    "flousflow_accounting": "محاسبة فلوس فلو",
    "flousflow_receipt_books": "دفاتر سندات المندوبين",
    "flousflow_whatsapp": "واتساب الأعمال",
    "flousflow_whatsapp_meta": "واتساب ميتا الرسمي",
    "flousflow_zatca": "الفوترة الإلكترونية زاتكا",
    "international_procurement": "المشتريات الدولية",
    "manufacturing_cost_control": "ضبط تكاليف التصنيع",
    "minimalism_theme": "سمة الواجهة البسيطة",
    "mohammed_home_launcher": "مشغّل التطبيقات الرئيسي",
    "mohammed_hr": "الموارد البشرية والرواتب",
    "mrp_actual_cost_extension": "تكلفة التصنيع الفعلية",
    "odoo_auto_direction": "الاتجاه التلقائي عربي/إنجليزي",
    "odoo_esy_brand": "هوية OdooESY",
    "odoo_esy_website": "الموقع التسويقي",
    "poultry_farm": "مزرعة الدواجن",
    "purple_checkbox_theme": "سمة خانات الاختيار",
    "sale_return_manager": "مرتجعات المبيعات",
    "sale_stock_by_warehouse": "مبيعات ومخزون حسب المستودع",
    "supermarket_management": "إدارة السوبرماركت",
    "telegram_bot_m2o": "بوت Telegram",
    "travel_tourism": "السفر والسياحة",
    "warehouse_physical_count": "الجرد الفعلي للمخزون",
}


class IrModuleModule(models.Model):
    _inherit = "ir.module.module"

    def _compute_display_name(self):
        super()._compute_display_name()
        lang = self.env.context.get("lang") or ""
        if not lang.startswith("ar"):
            return
        for module in self:
            label = ARABIC_APP_NAMES.get(module.name)
            if label:
                module.display_name = label
