FlousFlow POS Camera Scanner - Odoo 19 Community

ما الذي تضيفه الإضافة؟
- زر كاميرا إضافي في شريط نقاط البيع.
- يستخدم ماسح الباركود الأصلي في Odoo عبر BarcodeDialog و barcode_reader.
- يرسل نتيجة القراءة إلى قارئ POS الأصلي، حتى يتولى Odoo البحث عن المنتج وإضافته للسلة.
- لا تعدل ملفات Odoo الأساسية.

التثبيت:
1) فك ضغط المجلد flousflow_pos_camera_scanner إلى:
   C:\odoo-dev\custom-addons\flousflow_pos_camera_scanner

2) تأكد أن addons_path في odoo.conf يتضمن:
   C:\odoo-dev\custom-addons

3) أعد تشغيل خدمة Odoo:
   Restart-Service odoo-server-19.0

4) افتح Odoo، فعّل وضع المطور، ثم حدّث قائمة التطبيقات.
5) ابحث عن FlousFlow POS Camera Scanner وثبّته.
6) حدّث صفحة نقاط البيع تحديثاً قسرياً Ctrl+Shift+R.

مهم:
- يجب فتح POS عبر HTTPS على الهاتف (أو localhost) حتى يسمح المتصفح باستخدام الكاميرا.
- وافق على إذن الكاميرا واختر استخدام الكاميرا الخلفية إذا طلب المتصفح ذلك.
- الإضافة تستخدم زرّاً إضافياً؛ لا تستبدل زر Odoo الأصلي.
- إذا فشل التثبيت بسبب اختلاف اسم قالب Navbar في نسخة Odoo لديك، أرسل الخطأ وسنطابق XPath مع قالبك.
- اختبر أولاً بباركود منتج موجود ومتاح في نقطة البيع.
