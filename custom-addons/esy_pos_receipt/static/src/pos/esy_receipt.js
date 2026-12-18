/** @odoo-module **/
// ============================================================================
// Odoo.Esy — POS Receipts: several copies per order, each with its own
// design, and one copy per product-category section.
//
// HOW IT WORKS
//   The POS prints through PosStore.printReceipt(). This patch intercepts
//   only the full (non-basic) print of an order, resolves the order's
//   server id (syncing the order first when print fires before sync, so
//   a just-paid order still gets its copies), asks the server for the
//   receipt copies (pos.order.esy_get_receipt_copies), and prints all of
//   them in one batch (one print dialog / one print job). Every other
//   case — basic/gift receipt, bill before validation, an order that
//   still has no server id after a sync attempt, feature disabled, no
//   copies configured, or a server error — falls back to the standard
//   single receipt, so printing can never break.
//
//   The server computes the split (customer copy = full order; section
//   copy = only that category's lines, skipped when empty), so the
//   frontend only renders and prints.
// ============================================================================

import { patch } from "@web/core/utils/patch";
import { Component } from "@odoo/owl";
import { PosStore } from "@point_of_sale/app/services/pos_store";
import { _t } from "@web/core/l10n/translation";

export class EsyReceiptBatch extends Component {
    static template = "esy_pos_receipt.EsyReceiptBatch";
    static props = {
        copies: { type: Array },
        order: { type: Object },
    };

    formatAmount(value, currency) {
        const num = Number(value || 0);
        return `${num.toFixed(2)} ${currency || ""}`.trim();
    }

    settings(copy) {
        return copy.settings || {};
    }

    // Outer receipt box: font, size, text color and paper width.
    copyStyle(copy) {
        const s = this.settings(copy);
        const parts = [];
        if (s.font_family) {
            parts.push(`font-family: ${s.font_family}`);
        }
        if (s.font_size) {
            parts.push(`font-size: ${s.font_size}px`);
        }
        if (s.text_color) {
            parts.push(`color: ${s.text_color}`);
        }
        if (s.width_px) {
            parts.push(`width: ${s.width_px}px`);
            parts.push("margin-inline: auto");
        }
        return parts.join("; ");
    }

    templateClass(copy) {
        return `esy-tpl-${this.settings(copy).template_style || "classic"}`;
    }

    // Copy title band: accent background, header-colored text/border.
    titleStyle(copy) {
        const s = this.settings(copy);
        const parts = [];
        if (s.accent_color) {
            parts.push(`background: ${s.accent_color}`);
        }
        if (s.header_color) {
            parts.push(`color: ${s.header_color}`);
            parts.push(`border-color: ${s.header_color}`);
        }
        return parts.join("; ");
    }

    companyStyle(copy) {
        const s = this.settings(copy);
        return s.header_color ? `color: ${s.header_color}` : "";
    }

    // Lines header row + totals separators use the header color.
    ruleStyle(copy) {
        const s = this.settings(copy);
        return s.header_color ? `border-color: ${s.header_color}` : "";
    }

    grandTotalStyle(copy) {
        const s = this.settings(copy);
        const parts = [];
        if (s.header_color) {
            parts.push(`border-top: 2px solid ${s.header_color}`);
            parts.push(`color: ${s.header_color}`);
        }
        if (s.accent_color) {
            parts.push(`background: ${s.accent_color}`);
        }
        return parts.join("; ");
    }

    showTax(copy) {
        return this.settings(copy).show_tax !== false;
    }

    showPayments(copy) {
        return (
            this.settings(copy).show_payments !== false &&
            copy.payments &&
            copy.payments.length
        );
    }
}

patch(PosStore.prototype, {
    async printReceipt({
        basic = false,
        order = this.getOrder(),
        printBillActionTriggered = false,
    } = {}) {
        // The multi-copy path needs the order's server id to ask the
        // server for its copies. A synced order carries that id as a
        // positive integer (order.isSynced is exactly "typeof id is
        // number"); before sync the id is a local string and an RPC with
        // it would fail. When print fires before the order synced, sync
        // it first and re-check, so a paid order still prints its copies.
        const serverIdOf = (ord) =>
            ord && ord.isSynced && Number.isInteger(ord.id) && ord.id > 0
                ? ord.id
                : null;
        let serverId = serverIdOf(order);
        if (!serverId && order && !basic && !printBillActionTriggered) {
            try {
                await this.syncAllOrders({ orders: [order] });
            } catch (error) {
                // Sync failed (e.g. offline): fall through to the
                // standard receipt below.
            }
            serverId = serverIdOf(order);
        }
        const multiCopy =
            !basic && !printBillActionTriggered && Boolean(serverId);
        if (!multiCopy) {
            return super.printReceipt({ basic, order, printBillActionTriggered });
        }
        let copies = null;
        try {
            copies = await this.data.call("pos.order", "esy_get_receipt_copies", [
                serverId,
            ]);
        } catch (error) {
            copies = null;
        }
        if (!copies || !copies.length) {
            return super.printReceipt({ basic, order, printBillActionTriggered });
        }
        const result = await this.printer.print(
            EsyReceiptBatch,
            { copies, order },
            this.printOptions
        );
        if (result) {
            const count = order.nb_print ? order.nb_print + 1 : 1;
            if (order.isSynced) {
                const wasDirty = order.isDirty();
                await this.data.write("pos.order", [order.id], { nb_print: count });
                if (!wasDirty) {
                    order._dirty = false;
                }
            } else {
                order.nb_print = count;
            }
        }
        if (result?.warningCode) {
            this.displayPrinterWarning(result, _t("Receipt Printer"));
        }
        return result;
    },
});
