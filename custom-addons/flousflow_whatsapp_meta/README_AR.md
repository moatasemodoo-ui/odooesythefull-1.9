# موصل Meta Cloud API لـ FlousFlow (Odoo 19 Community)

هذه إضافة مكمّلة (`flousflow_whatsapp_meta`) وليست نسخة من تطبيق Enterprise. تعتمد على إضافة `flousflow_whatsapp` الأصلية المرخّصة LGPL-3، وتحافظ على صندوق الوارد ونظام المحادثات وتوزيع الفرق وCRM والمبيعات والمحاسبة الموجود في المصدر الأساسي.

## ما يفعله هذا الإصدار التجريبي

- يضيف حقول Meta لكل رقم WhatsApp: Phone Number ID وWABA ID ورمز الوصول.
- يضيف اختبار اتصال Graph API.
- يستقبل Webhooks عبر `/flousflow/whatsapp/meta/webhook`.
- يتحقق من `X-Hub-Signature-256` على البايتات الخام باستخدام App Secret.
- يمرر الرسائل النصية الواردة إلى `flousflow.whatsapp.connector.event.ingest_inbound()` حتى تستخدم نفس محرك المحادثات والتوزيع والإشعارات.
- يحدّث حالات sent/delivered/read/failed.
- يرسل الرسائل الموجودة في Outbox عبر Graph API v27.0 (نص/صورة/مستند/صوت مدعوم).
- يمنع إرسال الرسائل الحرة بعد نافذة خدمة 24 ساعة؛ لا تُرسل القوالب المعتمدة في هذا الإصدار.
- يدعم رفع وإرسال صور ومستندات وصوت عند استخدام أنواع الرسائل المدعومة وسياسة الوسائط الأساسية.

## قيود يجب معرفتها قبل الاستخدام

- هذا إصدار تكامل أولي للاختبار، وليس الإصدار التجاري النهائي.
- بيانات Meta لكل رقم تُدخل يدويًا في صفحة الرقم، أو عبر زر "ربط عبر تسجيل Meta المضمّن" (Embedded Signup) في صفحة الرقم — يتطلب اعتماد Meta Tech Provider وAdvanced Access وConfiguration ID صالحًا، ويجب اختباره بعد اعتماد تطبيق المطوّر وفي متصفح حي (تدفق Meta لا يمكن اختباره بوحدة Odoo).
- يرسل هذا الإصدار القوالب المعتمدة عبر Meta Cloud API (اسم القالب، اللغة، متغيرات {{1}}، ومكونات اختيارية، وترويسة مستند PDF عبر رفع الوسائط). الرد النصي الحر يخضع لنافذة خدمة WhatsApp (24 ساعة)؛ خارجها يجب استخدام قالب معتمد. القوالب نفسها لا تُزامَن من Meta بعد (لا استيراد لقائمة القوالب المعتمدة).
- Webhook الوارد يحفظ النصوص وبيانات الرسائل الإعلامية الأساسية فقط في هذا الإصدار؛ تنزيل مرفقات Meta الواردة وعرضها داخل Inbox لم يُنفّذ بعد.
- لا تستخدم مقاطع الفيديو؛ سياسة FlousFlow الأساسية تمنع الفيديو.
- حقل Access Token محمي بصلاحيات مجموعة مسؤول WhatsApp لكنه مخزّن في قاعدة البيانات. قبل البيع/الإنتاج يجب إضافة تشفير في حالة السكون أو مدير أسرار، وتحديد سياسة تدوير الرموز.
- يجب نشر Odoo على HTTPS عام صالح وإضافة Webhook URL في Meta. عنوان localhost لا يمكن لMeta الوصول إليه.
- يجب اشتراك WABA في تطبيقك لتلقي Webhooks (`/{WABA-ID}/subscribed_apps`) من Meta.

## متطلبات Meta

- Meta App مع منتج WhatsApp.
- `whatsapp_business_messaging` و`whatsapp_business_management`.
- App Secret وVerify Token.
- Phone Number ID وWABA ID وAccess Token لكل رقم.
- لتوزيع المنتج على عملاء خارجيين: Embedded Signup v4، اعتماد التطبيق، Advanced Access، والتحقق/اعتماد Tech Provider لدى Meta.

## التثبيت

1. انسخ إضافة `flousflow_whatsapp` الأصلية إلى مجلد الإضافات باسم `flousflow_whatsapp`.
2. انسخ هذه الإضافة بجانبها باسم `flousflow_whatsapp_meta`.
3. حدّث قائمة التطبيقات وثبّت `FlousFlow WhatsApp - Meta Cloud API` بعد تثبيت الإضافة الأساسية.
4. افتح Settings > WhatsApp CRM لإدخال App Secret وWebhook Verify Token.
5. افتح WhatsApp > Configuration > Numbers، وافتح الرقم، وأدخل Phone Number ID وWABA ID وAccess Token، ثم اضغط Test Meta Connection.
6. اضبط عنوان Webhook في Meta إلى `https://YOUR-HOST/flousflow/whatsapp/meta/webhook` واختر verify token نفسه واشترك في حقل `messages`.

## Graph API

القيمة الافتراضية `v27.0` وفق جدول إصدارات Graph API بتاريخ 18 نوفمبر 2026. غيّرها في إعدادات Odoo عند الحاجة بعد مراجعة تغييرات Meta.

## الترخيص والحقوق

هذا الموصل الجديد مرخّص LGPL-3. يجب الاحتفاظ بملفات LICENSE وإشعارات حقوق المصدر الأصلي Flous Flow عند إعادة التوزيع، ومراجعة شروط Meta قبل البيع التجاري.
