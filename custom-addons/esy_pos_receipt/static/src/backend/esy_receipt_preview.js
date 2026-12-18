/** @odoo-module **/
// ============================================================================
// Odoo.Esy — POS Receipts: live design preview for the receipt-copy form.
//
// Renders a SAMPLE receipt with the copy's current design settings
// (template, font, size, colors, paper width, logo/tax/payments toggles,
// header/footer text) and re-renders as the owner edits the fields, so
// what is seen here is what prints at the POS. The markup and CSS classes
// mirror the POS receipt (EsyReceiptBatch + esy_receipt.css); only the
// data is a sample.
// ============================================================================

import { Component, onWillStart, onWillUpdateProps, useState } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { standardFieldProps } from "@web/views/fields/standard_field_props";

// Must match ESY_FONT_STACKS / ESY_FONT_SIZES / ESY_PAPER_WIDTHS in
// models/receipt_copy.py so the preview resolves settings exactly like
// the printed receipt.
const FONT_STACKS = {
    sans: "'Segoe UI', Tahoma, Arial, sans-serif",
    arial: "Arial, Helvetica, sans-serif",
    tahoma: "Tahoma, Geneva, sans-serif",
    cairo: "'Cairo', 'Segoe UI', Tahoma, sans-serif",
    amiri: "'Amiri', 'Traditional Arabic', serif",
    mono: "'Courier New', Courier, monospace",
};
const FONT_SIZES = { small: 11, normal: 13, large: 16 };
const PAPER_WIDTHS = { 58: 219, 80: 302 };

const SAMPLE_LINES = [
    { product: "مندي دجاج", qty: 2, amount: 90.0 },
    { product: "لحم مشوي", qty: 1, amount: 65.0 },
    { product: "مشروب غازي", qty: 2, amount: 10.0 },
];

export class EsyReceiptPreview extends Component {
    static template = "esy_pos_receipt.EsyReceiptPreview";
    static props = { ...standardFieldProps };

    setup() {
        this.orm = useService("orm");
        this.state = useState({ logoUrl: "", companyName: "" });
        onWillStart(async () => {
            await this.loadCompany();
        });
        onWillUpdateProps(async (nextProps) => {
            const before = this.configIdOf(this.props.record);
            const after = this.configIdOf(nextProps.record);
            if (before !== after) {
                await this.loadCompany(after);
            }
        });
    }

    configIdOf(record) {
        const value = record?.data?.config_id;
        if (!value) {
            return null;
        }
        if (typeof value === "object") {
            return value.id ?? value.resId ?? null;
        }
        return value;
    }

    async loadCompany(configId = this.configIdOf(this.props.record)) {
        if (!configId) {
            this.state.logoUrl = "";
            this.state.companyName = "";
            return;
        }
        try {
            const [config] = await this.orm.read("pos.config", [configId], [
                "company_id",
            ]);
            const company = config?.company_id;
            const companyId = Array.isArray(company) ? company[0] : company?.id;
            this.state.companyName = Array.isArray(company)
                ? company[1]
                : company?.display_name || "";
            this.state.logoUrl = companyId
                ? `/web/image/res.company/${companyId}/logo`
                : "";
        } catch (error) {
            this.state.logoUrl = "";
            this.state.companyName = "";
        }
    }

    get data() {
        return this.props.record.data || {};
    }

    get settings() {
        const d = this.data;
        return {
            template_style: d.template_style || "classic",
            font_family: FONT_STACKS[d.font_family] || FONT_STACKS.sans,
            font_size: FONT_SIZES[d.font_size] || 13,
            header_color: d.header_color || "#0e7c66",
            text_color: d.text_color || "#16242e",
            accent_color: d.accent_color || "#d9efe8",
            width_px: PAPER_WIDTHS[d.paper_width] || 302,
            show_logo: d.show_logo !== false,
            show_tax: d.show_tax !== false,
            show_payments: d.show_payments !== false,
            header_text: d.header_text || "",
            footer_text: d.footer_text || "",
        };
    }

    get isSection() {
        return this.data.copy_type === "section";
    }

    get isKitchen() {
        return this.data.design === "kitchen";
    }

    get copyName() {
        return this.data.name || "فاتورة الزبون";
    }

    get sectionName() {
        const value = this.data.section_id;
        if (!value) {
            return "";
        }
        if (Array.isArray(value)) {
            return value[1] || "";
        }
        return value.display_name || value.name || "";
    }

    get lines() {
        return this.isSection ? SAMPLE_LINES.slice(0, 2) : SAMPLE_LINES;
    }

    get subtotal() {
        return this.lines.reduce((sum, line) => sum + line.amount, 0);
    }

    get tax() {
        return Math.round(this.subtotal * 0.15 * 100) / 100;
    }

    get total() {
        return this.subtotal + this.tax;
    }

    get companyLabel() {
        return this.state.companyName || "اسم الشركة";
    }

    get showLogo() {
        return this.settings.show_logo && Boolean(this.state.logoUrl);
    }

    get showPayments() {
        return this.settings.show_payments && !this.isSection && !this.isKitchen;
    }

    get templateClass() {
        return `esy-tpl-${this.settings.template_style}`;
    }

    get copyStyle() {
        const s = this.settings;
        return [
            `font-family: ${s.font_family}`,
            `font-size: ${s.font_size}px`,
            `color: ${s.text_color}`,
            `width: ${s.width_px}px`,
            "margin-inline: auto",
        ].join("; ");
    }

    get titleStyle() {
        const s = this.settings;
        return [
            `background: ${s.accent_color}`,
            `color: ${s.header_color}`,
            `border-color: ${s.header_color}`,
        ].join("; ");
    }

    get companyStyle() {
        return `color: ${this.settings.header_color}`;
    }

    get ruleStyle() {
        return `border-color: ${this.settings.header_color}`;
    }

    get grandTotalStyle() {
        const s = this.settings;
        return [
            `border-top: 2px solid ${s.header_color}`,
            `color: ${s.header_color}`,
            `background: ${s.accent_color}`,
        ].join("; ");
    }

    formatAmount(value) {
        return `${Number(value || 0).toFixed(2)} ر.س`;
    }
}

export const esyReceiptPreviewField = {
    component: EsyReceiptPreview,
    supportedTypes: ["boolean"],
};

registry.category("fields").add("esy_receipt_preview", esyReceiptPreviewField);
