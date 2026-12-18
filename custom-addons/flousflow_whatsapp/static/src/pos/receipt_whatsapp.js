/** @odoo-module **/
// ============================================================================
// FlousFlow WhatsApp — "Send Receipt via WhatsApp" button on the POS receipt
// screen (Odoo 19, point_of_sale).
//
// VERIFIED against Odoo 19 core (Round 7, 2026-11-24, branch 19.0):
//   - Import path `@point_of_sale/app/screens/receipt_screen/
//     receipt_screen` and `export class ReceiptScreen` exist.
//   - `this.pos = usePos()` in ReceiptScreen.setup(), so `this.pos` exists
//     after super.setup(); the `notification` service is used by the
//     screen itself; `patch(ReceiptScreen.prototype, {...})` is the
//     correct Odoo 19 two-argument form.
//   - The screen exposes the current order as `this.currentOrder`
//     (`pos.models["pos.order"].getBy("uuid", this.props.orderUuid)`)
//     and the partner as `order.getPartner()` (camelCase); the Odoo 17
//     style `this.pos.get_order()` / `order.get_partner()` /
//     `order.server_id` is gone in Odoo 19 — the old code would throw
//     while rendering the receipt screen. The getters below prefer the
//     Odoo 19 APIs and keep the old names only as a defensive fallback.
//   - The template anchor is `//div[hasclass('receipt-options')]`
//     (see receipt_whatsapp.xml); the old `div.buttons` anchor matched
//     nothing in Odoo 19 and blocked the whole POS till from loading.
//   - The backend order id is `order.id` once synced (with
//     `server_id` kept as fallback); `pos_reference` still resolves an
//     order that has not been pushed yet (see
//     `models/pos_order.py::action_send_receipt_whatsapp_pos`).
//   - `orm` is a standard web-client service; its use from a POS screen
//     is the one item still unconfirmed statically (core uses
//     `this.pos.data.call(...)` in this context).
//
// LIVE TEST still required on a test database before a live till:
// load the POS, pay an order with a partner, confirm the button appears
// on the receipt screen and sends end-to-end. See
// `logs/round4-pos-screen.md` for the full checklist.
//
// WHY THE RECEIPT SCREEN (and not the payment screen):
// the backend `pos.order` record — and therefore its `server_id` — only
// exists after the order is validated and pushed, i.e. on the receipt
// screen. On the payment screen there is nothing to send yet.
//
// HOW THE SEND WORKS (no new send path was invented):
// the button calls `pos.order.action_send_receipt_whatsapp_pos` (see
// `models/pos_order.py`). That method reuses the backend handler from the
// previous round: it runs the same guards as
// `pos.order.action_send_receipt_whatsapp`, creates the existing
// `flousflow.whatsapp.pos.order.send.wizard` with the single available
// number / customer phone, and calls its `action_send`, which builds the
// invoice PDF (posted invoice) or the plain-text receipt and queues it via
// `flousflow.whatsapp.message.queue_outbound`. When several numbers or
// several customer phones exist, the touchscreen cannot choose between
// them, so the server answers `ok: False` and the cashier is asked to send
// from the POS order form in the backend, where the wizard offers the
// choice.
// ============================================================================

import { patch } from "@web/core/utils/patch";
import { useState } from "@odoo/owl";
import { useService } from "@web/core/utils/hooks";
import { _t } from "@web/core/l10n/translation";
import { ReceiptScreen } from "@point_of_sale/app/screens/receipt_screen/receipt_screen";

patch(ReceiptScreen.prototype, {
    setup() {
        super.setup();
        this.orm = useService("orm");
        this.notification = useService("notification");
        this.whatsappState = useState({ sending: false });
    },

    /**
     * The current order, Odoo 19 style. ReceiptScreen exposes it as
     * `this.currentOrder`; the Odoo 17 `this.pos.get_order()` is kept
     * only as a defensive fallback and is expected to be absent.
     */
    get _currentPosOrder() {
        if (this.currentOrder) {
            return this.currentOrder;
        }
        if (this.pos && typeof this.pos.get_order === "function") {
            return this.pos.get_order();
        }
        return null;
    },

    /**
     * Show the button only when the current order has a partner: without
     * a partner there is no customer phone to send the receipt to (the
     * backend guards would reject the send anyway; hiding the button
     * keeps the till screen clean).
     */
    get canSendReceiptWhatsapp() {
        const order = this._currentPosOrder;
        if (!order) {
            return false;
        }
        const partner =
            typeof order.getPartner === "function"
                ? order.getPartner()
                : typeof order.get_partner === "function"
                  ? order.get_partner()
                  : order.partner;
        return Boolean(partner);
    },

    /** Same label as the backend POS-order form button (already translated). */
    get whatsappButtonLabel() {
        return _t("Send Receipt via WhatsApp");
    },

    /**
     * Send the current receipt via WhatsApp.
     *
     * `order.id` is the backend pos.order id once the order has been
     * pushed (Odoo 19; `server_id` kept as fallback); `pos_reference`
     * is sent as well so the server can resolve the order when no id
     * is set yet. The server answers `{ok, phone, message}` on success
     * or `{ok: false, error}` when the cashier must use the backend
     * form instead.
     */
    async sendReceiptWhatsapp() {
        if (this.whatsappState.sending) {
            return;
        }
        const order = this._currentPosOrder;
        if (!order) {
            return;
        }
        this.whatsappState.sending = true;
        try {
            const result = await this.orm.call(
                "pos.order",
                "action_send_receipt_whatsapp_pos",
                [order.id || order.server_id || 0],
                { pos_reference: order.pos_reference || order.name || false }
            );
            if (result && result.ok) {
                this.notification.add(
                    result.message ||
                        _t("Receipt queued for delivery to %(phone)s.", {
                            phone: result.phone,
                        }),
                    { type: "success" }
                );
            } else {
                this.notification.add(
                    (result && result.error) ||
                        _t("Could not send the receipt by WhatsApp."),
                    { type: "danger" }
                );
            }
        } catch (error) {
            this.notification.add(
                (error && error.data && error.data.message) ||
                    (error && error.message) ||
                    _t("Could not send the receipt by WhatsApp."),
                { type: "danger" }
            );
        } finally {
            this.whatsappState.sending = false;
        }
    },
});
