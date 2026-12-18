# -*- coding: utf-8 -*-
"""Gemini-vision extraction of supplier bills for ESY Bill OCR.

Reuses the EXISTING ``GeminiClient`` of ``esy_ai_assistant`` (same API
key parameter ``esy_ai_assistant.gemini_api_key`` and model parameter
``esy_ai_assistant.gemini_model``): no new account, no new secret.

The model is asked for ONE JSON object. The prompt is deliberately
strict: anything unreadable must come back as ``null`` — a guessed
money figure is worse than a missing one, because a human reviews
every extraction before any bill exists.
"""
import json
import logging

from odoo.addons.esy_ai_assistant.services.gemini_client import (
    GeminiClient,
    GeminiError,
)

_logger = logging.getLogger(__name__)

SUPPORTED_MIME_TYPES = (
    "image/png",
    "image/jpeg",
    "image/webp",
    "application/pdf",
)

EXTRACTION_PROMPT = """أنت قارئ فواتير دقيق. أمامك صورة أو ملف PDF لفاتورة مورد (فاتورة شراء).

استخرج البيانات التالية وأعدها ككائن JSON واحد فقط، دون أي نص إضافي ودون علامات تنسيق:

{
  "vendor_name": اسم المورّد كما هو مكتوب، أو null,
  "vendor_vat": الرقم الضريبي للمورّد إن وُجد، أو null,
  "invoice_number": رقم الفاتورة، أو null,
  "invoice_date": تاريخ الفاتورة بصيغة YYYY-MM-DD، أو null,
  "currency": رمز العملة إن ذُكر (مثل YER أو SAR)، أو null,
  "subtotal": المبلغ قبل الضريبة كما هو مطبوع، أو null,
  "tax_total": مبلغ الضريبة كما هو مطبوع، أو null,
  "total": الإجمالي النهائي كما هو مطبوع، أو null,
  "lines": [
    {
      "description": اسم/وصف المنتج كما هو مكتوب,
      "barcode": الباركود أو رمز المنتج إن وُجد، أو null,
      "quantity": الكمية كرقم,
      "unit_price": سعر الوحدة كرقم,
      "tax_rate": نسبة الضريبة على هذا البند بالنسبة المئوية (مثل 15)، أو null إن لم تُذكر,
      "line_total": إجمالي سطر البند كما هو مطبوع، أو null,
      "uncertain": true إذا كان أي رقم في هذا السطر غير واضح تماماً في الصورة، وإلا false
    }
  ]
}

قواعد صارمة:
- انسخ الأرقام كما هي مطبوعة تماماً؛ لا تحسب ولا تقرّب ولا تخمّن.
- إذا كان أي حقل غير مقروء بوضوح فأعد null بدلاً من التخمين.
- الأرقام أعداد عادية بلا فواصل آلاف وبلا رموز عملات.
- تجاهل بنود الشحن والخصم ما لم تكن سطراً مستقلاً بمبلغ؛ لا تخترع بنوداً غير موجودة.
- إذا لم تكن الوثيقة فاتورة أصلاً، أعد الحقول كلها null وقائمة lines فارغة.
"""


class BillOcrExtractor(GeminiClient):
    """Gemini client specialised for one-shot invoice extraction."""

    def extract_invoice(self, file_b64, mime_type):
        """Send one document to Gemini and return the parsed dict.

        Raises ``GeminiError`` (Arabic, user-facing) on any transport,
        HTTP or parsing failure — the caller turns it into one clean
        error and creates nothing.
        """
        payload = {
            "contents": [
                {
                    "role": "user",
                    "parts": [
                        {"text": EXTRACTION_PROMPT},
                        {
                            "inlineData": {
                                "mimeType": mime_type,
                                "data": file_b64,
                            }
                        },
                    ],
                }
            ],
            "generationConfig": {
                "temperature": 0.1,
                "maxOutputTokens": 8192,
                "responseMimeType": "application/json",
            },
        }
        data = self._post(payload)
        text = self._extract_text(data)
        if not text:
            raise GeminiError(
                "لم يرجع Gemini أي نتيجة من هذه الصورة. "
                "تأكد أن الملف صورة واضحة أو PDF لفاتورة، وحاول مرة أخرى."
            )
        try:
            parsed = json.loads(text)
        except ValueError:
            # Gemini occasionally wraps the JSON in prose or markdown
            # despite responseMimeType — retry with the outermost
            # brace span before giving up.
            start, end = text.find("{"), text.rfind("}")
            parsed = None
            if 0 <= start < end:
                try:
                    parsed = json.loads(text[start : end + 1])
                except ValueError:
                    parsed = None
            if parsed is None:
                _logger.warning(
                    "ESY Bill OCR: Gemini returned non-JSON text: %r",
                    text[:300],
                )
                raise GeminiError(
                    "تعذّرت قراءة نتيجة الاستخراج من Gemini. حاول مرة أخرى، "
                    "وإذا تكرر الأمر جرّب صورة أوضح للفاتورة."
                )
        if not isinstance(parsed, dict):
            raise GeminiError(
                "نتيجة الاستخراج من Gemini غير صالحة. حاول مرة أخرى."
            )
        return parsed
