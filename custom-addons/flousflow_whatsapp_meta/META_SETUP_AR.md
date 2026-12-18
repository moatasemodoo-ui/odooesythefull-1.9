# إعداد Meta Webhooks

Webhook callback URL:

`https://YOUR_PUBLIC_HTTPS_HOST/flousflow/whatsapp/meta/webhook`

Verify token: أنشئ قيمة عشوائية طويلة من عندك، وضعها في Odoo ضمن Settings > WhatsApp CRM ثم أدخل القيمة نفسها في إعداد Webhooks داخل Meta.

Webhook fields: اشترك في `messages`.

App Secret: أدخله في إعدادات Odoo. يستخدم فقط للتحقق من `X-Hub-Signature-256`.

بعد ربط كل رقم في Odoo، اشترك WABA في التطبيق باستخدام Graph API:

`POST /{WABA_ID}/subscribed_apps`

مع رمز وصول لديه الصلاحيات المناسبة.

لا ترسل App Secret أو Access Token في المحادثات أو سجلات عامة. استخدم HTTPS صالحًا، وقيد الوصول إلى لوحة Odoo، ودوّر الرموز عند الاشتباه بتسربها.
