import hmac
import json
import logging
from odoo import http
from odoo.http import request, Response

_logger = logging.getLogger(__name__)

# Local security patch (OdooESY, 2026-12-10, F-02): the upstream controller
# resolved bots by a LIKE suffix match on the live bot token (wildcard-
# bypassable) and treated the webhook secret as optional. This version
# routes by bot id and requires the Telegram secret-token header, compared
# in constant time. Authentication failures return a uniform 404 so
# unauthenticated callers learn nothing about the route.
MAX_WEBHOOK_BODY = 1024 * 1024


class TelegramWebhookController(http.Controller):

    @http.route(
        '/telegram/webhook/<int:bot_id>',
        type='http',
        auth='none',
        methods=['POST'],
        csrf=False,
    )
    def telegram_webhook(self, bot_id, **kwargs):
        """Handle incoming Telegram webhook updates (secret-authenticated)."""
        bot = request.env['telegram.bot'].sudo().search([
            ('id', '=', bot_id),
            ('state', '=', 'running'),
        ], limit=1)

        secret_token = request.httprequest.headers.get(
            'X-Telegram-Bot-Api-Secret-Token') or ''
        if (not bot or not bot.webhook_secret
                or not hmac.compare_digest(secret_token, bot.webhook_secret)):
            _logger.warning("Rejected unauthenticated telegram webhook request")
            return Response(
                json.dumps({'ok': False, 'error': 'Not found'}),
                content_type='application/json',
                status=404
            )

        if request.httprequest.content_length \
                and request.httprequest.content_length > MAX_WEBHOOK_BODY:
            return Response(
                json.dumps({'ok': False, 'error': 'Payload too large'}),
                content_type='application/json',
                status=413
            )

        try:
            raw = request.httprequest.data
            if len(raw) > MAX_WEBHOOK_BODY:
                return Response(
                    json.dumps({'ok': False, 'error': 'Payload too large'}),
                    content_type='application/json',
                    status=413
                )
            update = json.loads(raw.decode('utf-8'))
            if not isinstance(update, dict):
                raise ValueError('update is not a JSON object')
        except Exception:
            _logger.warning("Rejected malformed telegram webhook payload")
            return Response(
                json.dumps({'ok': False, 'error': 'Invalid JSON'}),
                content_type='application/json',
                status=400
            )

        update_type = next(
            (k for k in ('message', 'callback_query', 'my_chat_member')
             if k in update), 'other')
        _logger.info("Received %s update for bot %s", update_type, bot.id)

        try:
            self._process_update(bot, update)
        except Exception as e:
            _logger.exception("Error processing telegram update")
            # Don't return error to Telegram, or it will retry
            bot.last_error = str(e)

        return Response(
            json.dumps({'ok': True}),
            content_type='application/json',
            status=200
        )

    def _process_update(self, bot, update):
        """Process a Telegram update"""

        if 'message' in update:
            self._handle_message(bot, update['message'])

        elif 'callback_query' in update:
            self._handle_callback(bot, update['callback_query'])

        elif 'my_chat_member' in update:
            self._handle_chat_member(bot, update['my_chat_member'])

    def _handle_message(self, bot, message):
        """Handle incoming message"""
        Chat = request.env['telegram.bot.chat'].sudo()
        Message = request.env['telegram.bot.message'].sudo()

        # Get chat info
        chat_data = message.get('chat', {})
        telegram_chat_id = chat_data.get('id')
        user_data = message.get('from', {})

        if not telegram_chat_id:
            _logger.warning("No chat_id in message")
            return

        # Get or create chat (also creates res.partner for telegram user)
        chat = Chat._get_or_create_chat(bot, telegram_chat_id, user_data)

        # Log incoming message
        Message.create_from_telegram(chat, message, direction='incoming')

        # Get message text
        text = message.get('text', '')

        # Handle contact share (phone number)
        if 'contact' in message:
            contact = message['contact']
            if contact.get('phone_number'):
                phone = contact['phone_number']
                # Process phone sharing - link partners
                phone_partner = chat._handle_phone_shared(phone)

                # Send confirmation
                bot.send_message(
                    telegram_chat_id,
                    f"Дякую! Ваш номер {phone} збережено. 📞\n\nТепер ми зможемо зв'язатися з вами.",
                    reply_markup={'remove_keyboard': True}
                )

                # Reset waiting state if was waiting for phone
                if chat.waiting_for_field == 'phone':
                    chat.state = 'active'
                    chat.waiting_for_field = False
                return

        # Check if waiting for input
        if chat.state == 'waiting_input' and chat.waiting_for_field:
            chat.handle_input(text)
            return

        # Find matching command
        commands = bot.command_ids.filtered(lambda c: c.active)

        for cmd in commands.sorted('sequence'):
            if cmd.matches_message(text):
                cmd.execute(chat, message_text=text)
                return

        # No command matched - check for 'any' trigger
        any_cmd = commands.filtered(lambda c: c.trigger_type == 'any')
        if any_cmd:
            any_cmd[0].execute(chat, message_text=text)
            return

        # No command matched at all - forward to webhook if configured
        if bot.fallback_webhook_url:
            bot.forward_to_webhook(chat, text, message)
        elif not chat.phone:
            # No webhook - ask for phone if not provided yet
            chat.ask_for_phone()
        else:
            # User has phone, just acknowledge the message
            bot.send_message(
                telegram_chat_id,
                "Дякую за повідомлення! Наш менеджер зв'яжеться з вами найближчим часом. 🙏"
            )

    def _handle_callback(self, bot, callback_query):
        """Handle callback query (button click)"""
        Chat = request.env['telegram.bot.chat'].sudo()
        Message = request.env['telegram.bot.message'].sudo()

        callback_id = callback_query.get('id')
        callback_data = callback_query.get('data', '')
        user_data = callback_query.get('from', {})

        message = callback_query.get('message', {})
        chat_data = message.get('chat', {})
        telegram_chat_id = chat_data.get('id')

        if not telegram_chat_id:
            _logger.warning("No chat_id in callback query")
            return

        # Get or create chat
        chat = Chat._get_or_create_chat(bot, telegram_chat_id, user_data)

        # Log callback
        Message.create_callback(chat, callback_data)

        # Answer callback query (remove loading indicator)
        bot.answer_callback_query(callback_id)

        # Handle command callback (cmd:command_name)
        if callback_data.startswith('cmd:'):
            command_name = callback_data[4:]
            cmd = bot.command_ids.filtered(
                lambda c: c.active and c.name == command_name
            )
            if cmd:
                cmd[0].execute(chat, callback_data=callback_data)
                return

        # Find matching callback command
        commands = bot.command_ids.filtered(
            lambda c: c.active and c.trigger_type == 'callback'
        )

        for cmd in commands.sorted('sequence'):
            if cmd.matches_callback(callback_data):
                cmd.execute(chat, callback_data=callback_data)
                return

    def _handle_chat_member(self, bot, chat_member_update):
        """Handle chat member status change (bot blocked/unblocked)"""
        Chat = request.env['telegram.bot.chat'].sudo()

        chat_data = chat_member_update.get('chat', {})
        telegram_chat_id = chat_data.get('id')
        new_status = chat_member_update.get('new_chat_member', {}).get('status')

        if not telegram_chat_id:
            return

        chat = Chat.search([
            ('bot_id', '=', bot.id),
            ('telegram_chat_id', '=', str(telegram_chat_id)),
        ], limit=1)

        if chat:
            if new_status == 'kicked':
                chat.state = 'blocked'
                _logger.info(f"Chat {telegram_chat_id} blocked bot")
            elif new_status == 'member':
                chat.state = 'active'
                _logger.info(f"Chat {telegram_chat_id} unblocked bot")

    @http.route(
        '/telegram/test/<int:bot_id>',
        type='http',
        auth='user',
        methods=['GET'],
    )
    def test_bot(self, bot_id, **kwargs):
        """Test endpoint to verify bot configuration"""
        bot = request.env['telegram.bot'].browse(bot_id)

        if not bot.exists():
            return request.make_response('Bot not found', status=404)

        try:
            result = bot._call_telegram_api('getMe')
            return request.make_response(
                f"Bot @{result.get('username')} is working!\n"
                f"Webhook URL: {bot.webhook_url}",
                headers=[('Content-Type', 'text/plain')],
            )
        except Exception as e:
            return request.make_response(
                f"Error: {str(e)}",
                status=500,
                headers=[('Content-Type', 'text/plain')],
            )
