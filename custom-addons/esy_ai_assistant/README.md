# ESY AI Assistant

In-system AI assistant for Odoo.Esy (Odoo 19 Community). It answers
questions in Arabic (or English) about:

1. **How to use the system** — built-in help knowledge base
   (`services/help_knowledge.py`): sale orders, invoices, stock,
   customers, WhatsApp inbox, carpentry orders, global search,
   changing the password.
2. **Live company data** — six read-only tools
   (`services/ai_tools.py`): sales summary, top customers, stock
   level, customer info, invoices summary, low stock. Tools always
   run as the current user, never sudo, so Odoo access rights apply.

## Provider

Google Gemini (free tier) via the REST API
(`POST /v1beta/models/{model}:generateContent`, `x-goog-api-key`
header). Default model: `gemini-3-flash-preview`.

## Setup

1. Get a free API key from Google AI Studio.
2. Open the **AI Assistant** app (administrators only) and paste the
   key + model, then Save.
3. Press **Test Connection** to check the key against Gemini.
4. Chat from anywhere in the backend: click the emerald **AI**
   badge in the topbar systray, next to the Appearance/settings
   icon. A popup chat panel opens under the topbar, on top of the
   current page — it never navigates away.
   Ask in Arabic, e.g. «كم مبيعات اليوم؟» or «كيف أنشئ فاتورة؟».
   The panel can be minimized (header only) or closed (back to
   just the systray icon); closing it leaves the page exactly as
   it was. (Until 19.0.1.0.4 the entry point was a floating
   button in the bottom corner; the owner moved it to the topbar
   on 2026-11-30 because the button overlaid page content.)

Without a key, the popup shows a clear message asking the
administrator to set the key, and every send returns the same
friendly error instead of a traceback.

## Files

- `models/res_config_settings.py` — Settings (key + model) and the
  Test Connection button.
- `services/gemini_client.py` — Gemini REST client, function-calling
  loop, Arabic system prompt, friendly error mapping.
- `services/ai_tools.py` — the six data tools (read-only, current user).
- `services/help_knowledge.py` — Arabic how-to answers.
- `controllers/main.py` — JSON endpoints for the widget:
  `POST /esy_ai_assistant/chat/status` (key set? admin? Settings
  action id) and `POST /esy_ai_assistant/chat/message` (one
  question, session history of the last 10 turns). Plain JSON
  (`type='json2'`); the CSRF token is validated manually because
  the json2 dispatcher does not enforce it.
- `static/src/js/ai_assistant.js` — topbar popup widget (OWL
  component registered in the `systray` registry, sequence 37):
  distinctive emerald systray badge, popup panel anchored under
  the topbar (minimize/close), messages, typing indicator.
  Calls the JSON endpoints with `fetch` + the web client's
  `odoo.csrf_token`.
- `static/src/xml/ai_assistant.xml` — OWL template of the widget.
- `static/src/css/ai_assistant.css` — brand styling (emerald/navy/
  gold), scoped under `.esy-ai-systray`, no backdrop so the page
  stays interactive.
- `views/menu_views.xml` — app menu (administrators only) opens the
  Settings page; the chat is the systray icon, not a page.
- `views/res_config_settings_views.xml` — settings form with free-key
  instructions.
- `i18n/ar.po` — Arabic translations.

## UI correction (2026-11-27, user requirement)

The first version opened the chat as a separate page (controller
+ act_url menu). The user corrected this: clicking the AI button
must NOT navigate anywhere. The chat is now a floating popup widget
(OWL component mounted through `main_components`): a branded
floating button (bottom-right) opens a popup panel on top of the
current page, closable and minimizable, with no backdrop so the
page stays interactive. The chat page (`views/chat_page.xml`),
its standalone JavaScript (`static/src/js/chat.js`) and the
`GET /esy_ai_assistant/chat` route were removed; the app menu now
opens the Settings page (administrators only). A new
`POST /esy_ai_assistant/chat/status` endpoint tells the widget
whether the key is set and the Settings action id. The chat
behaviour (Gemini + tools + help base + graceful errors) is
unchanged. Re-installed and re-verified (see report); the
click-to-open interaction itself needs a live browser check
(subagent cannot drive the browser).

## Notes

- No Odoo core changes. No new database models (history is kept in
  the HTTP session only).
- The assistant never creates, modifies or deletes records.
- The free Gemini plan has a daily usage limit; upgrade the key later
  without changing the assistant.
