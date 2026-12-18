# -*- coding: utf-8 -*-
"""HTTP controllers for the ESY AI Assistant.

The chat itself is a popup widget in the Odoo backend (an OWL
component registered in the ``systray`` registry, opened from the
topbar icon); it never navigates away from the current page.
These JSON endpoints serve it:

* ``/esy_ai_assistant/chat/status`` (POST, JSON) — tells the widget
  whether the Gemini API key is set, whether the user is an admin,
  and the id of the Settings action (so the widget can open it).
* ``/esy_ai_assistant/chat/message`` (POST, JSON) — answers one
  question (Gemini with tools, session history of the last 10 turns).

The Gemini API key is read from the system parameters (sudo is only
used for that config value). All data tools run on the current user's
env, never sudo, so Odoo access rights are respected.
"""
import logging

from odoo import _, http
from odoo.http import request

from ..services.gemini_client import DEFAULT_MODEL, GeminiClient, GeminiError

_logger = logging.getLogger(__name__)

PARAM_API_KEY = "esy_ai_assistant.gemini_api_key"
PARAM_MODEL = "esy_ai_assistant.gemini_model"
HISTORY_LIMIT = 10


class EsyAiAssistantController(http.Controller):
    @http.route(
        "/esy_ai_assistant/chat/status",
        type="json2",
        auth="user",
        methods=["POST"],
    )
    def chat_status(self, csrf_token=None, **kwargs):
        # Note: the json2 dispatcher does not enforce CSRF itself, so the
        # token (sent in the JSON body by the widget) is validated here.
        if not request.validate_csrf(csrf_token):
            return {
                "error": _(
                    "Session expired. Please reload the page and try again."
                )
            }
        params = request.env["ir.config_parameter"].sudo()
        api_key = (params.get_param(PARAM_API_KEY, "") or "").strip()
        settings_action = request.env.ref(
            "esy_ai_assistant.action_esy_ai_assistant_settings",
            raise_if_not_found=False,
        )
        return {
            "has_api_key": bool(api_key),
            "is_admin": request.env.user.has_group("base.group_system"),
            "settings_action_id": settings_action.id if settings_action else None,
        }

    @http.route(
        "/esy_ai_assistant/chat/message",
        type="json2",
        auth="user",
        methods=["POST"],
    )
    def chat_message(self, message=None, csrf_token=None, **kwargs):
        # Note: the json2 dispatcher does not enforce CSRF itself, so the
        # token (sent in the JSON body by the widget) is validated here.
        if not request.validate_csrf(csrf_token):
            return {
                "error": _(
                    "Session expired. Please reload the page and try again."
                )
            }
        text = (message or "").strip()
        if not text:
            return {"error": _("Please type a question first.")}
        env = request.env
        params = env["ir.config_parameter"].sudo()
        api_key = (params.get_param(PARAM_API_KEY, "") or "").strip()
        model = (params.get_param(PARAM_MODEL, "") or "").strip() or DEFAULT_MODEL
        if not api_key:
            return {
                "error": _(
                    "The Gemini API key is not set. "
                    "Ask the administrator to set it in the AI Assistant Settings."
                )
            }
        history = request.session.get("esy_ai_assistant_history") or []
        history = history[-HISTORY_LIMIT:]
        try:
            client = GeminiClient(api_key=api_key, model=model)
            answer = client.chat(env, history, text)
        except GeminiError as exc:
            _logger.warning("ESY AI Assistant: Gemini error: %s", exc)
            return {"error": str(exc)}
        except Exception:  # noqa: BLE001 - never leak a traceback to the user
            _logger.exception("ESY AI Assistant: unexpected error")
            return {"error": _("Something went wrong. Please try again later.")}
        history = history + [
            {"role": "user", "text": text},
            {"role": "model", "text": answer},
        ]
        request.session["esy_ai_assistant_history"] = history[-HISTORY_LIMIT:]
        return {"answer": answer}
