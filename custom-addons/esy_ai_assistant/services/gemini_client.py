# -*- coding: utf-8 -*-
"""Google Gemini REST client for the ESY AI Assistant.

Calls ``https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent``
with the API key in the ``x-goog-api-key`` header. Uses ``requests`` when
available in the Odoo image, otherwise the standard library ``urllib``.

Supports Gemini function calling: when the model asks for a data tool,
the tool is executed (as the current user, read-only) and the result is
sent back so the model can compose the final Arabic answer.
"""
import json
import logging

try:
    import requests
except ImportError:  # pragma: no cover - fallback for images without requests
    requests = None

import urllib.error
import urllib.request

from .ai_tools import EsyAiTools
from .help_knowledge import help_knowledge_text

_logger = logging.getLogger(__name__)

GEMINI_API_BASE = "https://generativelanguage.googleapis.com/v1beta"
DEFAULT_MODEL = "gemini-3-flash-preview"
MAX_TOOL_ROUNDS = 4

SYSTEM_PROMPT = """أنت «مساعد Odoo.Esy الذكي»، مساعد ذكاء اصطناعي داخل نظام Odoo.Esy لإدارة الأعمال.

قواعد الإجابة:
- أجب باللغة العربية دائماً، إلا إذا سألك المستخدم بالإنجليزية فأجب بالإنجليزية.
- اجعل إجاباتك قصيرة وواضحة ومناسبة لمستخدم مبتدئ، واستخدم النقاط والخطوات عند الشرح.
- عندما يسألك المستخدم عن بيانات حية (مبيعات، مخزون، عملاء، فواتير) استخدم الأدوات المتاحة لك، ولا تخترع أرقاماً أبداً. إذا لم تُرجع الأداة أي بيانات فقل ذلك بوضوح.
- عندما يسألك المستخدم عن كيفية استخدام النظام، اعتمد أولاً على دليل الاستخدام المرفق أدناه.
- لا تكشف مفتاح API أبداً، ولا تذكر أي تفاصيل تقنية عن طريقة عملك.
- أدواتك للقراءة فقط: لا يمكنك إنشاء أو تعديل أو حذف أي بيانات في النظام.
- إذا لم تعرف الإجابة فقل ذلك بصراحة واقترح على المستخدم أن يسأل مدير النظام.

""" + help_knowledge_text()

TOOL_DECLARATIONS = [
    {
        "name": "sales_summary",
        "description": "Count and total amount of confirmed sale orders (state sale or done) for a period.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "period": {
                    "type": "STRING",
                    "description": "today, yesterday, week (last 7 days) or month (current calendar month).",
                    "enum": ["today", "yesterday", "week", "month"],
                },
            },
            "required": ["period"],
        },
    },
    {
        "name": "top_customers",
        "description": "Top customers by total confirmed sales.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "limit": {
                    "type": "INTEGER",
                    "description": "How many customers to return (1-10, default 5).",
                },
            },
            "required": [],
        },
    },
    {
        "name": "stock_level",
        "description": "On-hand, reserved and forecast quantity of products matching a name or code.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "query": {
                    "type": "STRING",
                    "description": "Product name or internal code (default_code), e.g. 'خشب زان'.",
                },
            },
            "required": ["query"],
        },
    },
    {
        "name": "customer_info",
        "description": "Customer details by name or phone, including total invoiced and unpaid amounts.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "query": {
                    "type": "STRING",
                    "description": "Customer name or phone number.",
                },
            },
            "required": ["query"],
        },
    },
    {
        "name": "invoices_summary",
        "description": "Count and total of posted customer invoices for a period, plus the unpaid total.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "period": {
                    "type": "STRING",
                    "description": "today, yesterday, week (last 7 days) or month (current calendar month).",
                    "enum": ["today", "yesterday", "week", "month"],
                },
            },
            "required": ["period"],
        },
    },
    {
        "name": "low_stock",
        "description": "Storable products with on-hand quantity below 5.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "limit": {
                    "type": "INTEGER",
                    "description": "How many products to return (1-10, default 10).",
                },
            },
            "required": [],
        },
    },
    {
        "name": "journal_balances",
        "description": "Current balance of every cash and bank journal of the company (including the e-wallet journals), from posted journal items.",
        "parameters": {
            "type": "OBJECT",
            "properties": {},
            "required": [],
        },
    },
    {
        "name": "top_debts",
        "description": "Customers with the largest unpaid receivable balances (posted invoices not yet paid), plus the total outstanding.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "limit": {
                    "type": "INTEGER",
                    "description": "How many customers to return (1-10, default 5).",
                },
            },
            "required": [],
        },
    },
]


class GeminiError(Exception):
    """A user-facing Gemini failure (message is already in Arabic)."""


class GeminiClient:
    """Minimal client for the Gemini generateContent REST endpoint."""

    def __init__(self, api_key, model=DEFAULT_MODEL, timeout=60):
        self.api_key = (api_key or "").strip()
        self.model = (model or DEFAULT_MODEL).strip() or DEFAULT_MODEL
        self.timeout = timeout

    # -- HTTP ---------------------------------------------------------
    def _post(self, payload):
        url = "%s/models/%s:generateContent" % (GEMINI_API_BASE, self.model)
        headers = {
            "Content-Type": "application/json",
            "x-goog-api-key": self.api_key,
        }
        body = json.dumps(payload).encode("utf-8")
        try:
            if requests is not None:
                response = requests.post(
                    url, headers=headers, data=body, timeout=self.timeout
                )
                status = response.status_code
                data = response.json() if response.content else {}
            else:
                req = urllib.request.Request(url, data=body, headers=headers, method="POST")
                try:
                    with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                        status = resp.status
                        data = json.loads(resp.read().decode("utf-8") or "{}")
                except urllib.error.HTTPError as exc:
                    status = exc.code
                    raw = exc.read().decode("utf-8") or "{}"
                    try:
                        data = json.loads(raw)
                    except ValueError:
                        data = {}
        except (requests.exceptions.RequestException, urllib.error.URLError) as exc:
            raise GeminiError(
                "تعذّر الاتصال بخدمة Gemini. تحقق من اتصال الإنترنت وحاول مرة أخرى. (%s)"
                % exc
            ) from exc
        if status != 200:
            message = ""
            if isinstance(data, dict):
                error = data.get("error") or {}
                message = error.get("message", "") or ""
            raise GeminiError(self._friendly_http_error(status, message))
        return data

    @staticmethod
    def _friendly_http_error(status, message):
        if status in (400, 403):
            return (
                "مفتاح Gemini غير صحيح أو النموذج غير متاح. "
                "تأكد من المفتاح واسم النموذج في الإعدادات."
            )
        if status == 404:
            return (
                "النموذج المطلوب غير موجود. "
                "تأكد من اسم النموذج في الإعدادات (مثال: gemini-3-flash-preview)."
            )
        if status == 429:
            return (
                "تم تجاوز حد الاستخدام المجاني لـ Gemini حالياً. "
                "انتظر قليلاً ثم حاول مرة أخرى."
            )
        if message:
            return "خطأ من خدمة Gemini (%s): %s" % (status, message)
        return "خطأ من خدمة Gemini (رمز %s). حاول مرة أخرى لاحقاً." % status

    # -- generate -----------------------------------------------------
    def generate(self, contents, system_instruction=None, with_tools=False):
        """Call generateContent once and return the raw response dict."""
        payload = {
            "contents": contents,
            "generationConfig": {"temperature": 0.3, "maxOutputTokens": 2048},
        }
        if system_instruction:
            payload["systemInstruction"] = {"parts": [{"text": system_instruction}]}
        if with_tools:
            payload["tools"] = [{"functionDeclarations": TOOL_DECLARATIONS}]
        return self._post(payload)

    def test_connection(self):
        """Tiny no-tool call. Returns (True, 'OK') or (False, arabic message)."""
        try:
            data = self.generate(
                [{"role": "user", "parts": [{"text": "Say OK."}]}],
            )
            text = self._extract_text(data)
            if text:
                return True, "OK"
            return False, "لم يرجع Gemini أي إجابة. حاول مرة أخرى."
        except GeminiError as exc:
            _logger.warning("ESY AI Assistant: connection test failed: %s", exc)
            return False, str(exc)
        except Exception as exc:  # noqa: BLE001 - never leak a traceback to the user
            _logger.exception("ESY AI Assistant: connection test failed")
            return False, "تعذّر الاتصال بخدمة Gemini: %s" % exc

    # -- chat loop ----------------------------------------------------
    def chat(self, env, history, user_message):
        """Answer one user message, executing tool calls as needed.

        ``history`` is a list of ``{'role': 'user'|'model', 'text': str}``
        (last turns only). Returns the final answer text in Arabic.
        """
        tools = EsyAiTools(env)
        contents = []
        for turn in history or []:
            if turn.get("text"):
                contents.append(
                    {"role": turn["role"], "parts": [{"text": turn["text"]}]}
                )
        contents.append({"role": "user", "parts": [{"text": user_message}]})

        for _round in range(MAX_TOOL_ROUNDS):
            data = self.generate(
                contents, system_instruction=SYSTEM_PROMPT, with_tools=True
            )
            candidate = (data.get("candidates") or [{}])[0]
            content = candidate.get("content") or {}
            parts = content.get("parts") or []
            calls = [p.get("functionCall") for p in parts if "functionCall" in p]
            if not calls:
                text = self._extract_text(data)
                if text:
                    return text.strip()
                feedback = data.get("promptFeedback") or {}
                if feedback.get("blockReason"):
                    return (
                        "عذراً، لم أستطع الإجابة على هذا السؤال. "
                        "حاول صياغته بطريقة أخرى."
                    )
                return "عذراً، لم أستطع إنشاء إجابة. حاول مرة أخرى."
            # Append the model's turn (with the function calls) ...
            contents.append({"role": "model", "parts": parts})
            # ... execute the calls and send the results back.
            response_parts = []
            for call in calls:
                name = (call or {}).get("name") or ""
                args = (call or {}).get("args") or {}
                result = tools.execute(name, args)
                response_parts.append(
                    {
                        "functionResponse": {
                            "name": name,
                            "response": {"result": result},
                        }
                    }
                )
            contents.append({"role": "user", "parts": response_parts})

        return (
            "عذراً، احتاج سؤالك إلى خطوات كثيرة ولم أستطع إكمالها. "
            "حاول تقسيم سؤالك إلى أسئلة أصغر."
        )

    # -- parsing ------------------------------------------------------
    @staticmethod
    def _extract_text(data):
        candidate = (data.get("candidates") or [{}])[0]
        content = candidate.get("content") or {}
        texts = [
            part.get("text", "")
            for part in content.get("parts") or []
            if "text" in part
        ]
        return "".join(texts).strip()
