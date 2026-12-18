/** @odoo-module **/
import { Component } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { standardFieldProps } from "@web/views/fields/standard_field_props";
import { usePopover } from "@web/core/popover/popover_hook";
import { _t } from "@web/core/l10n/translation";

function displayName(value) {
    if (!value) return "";
    if (Array.isArray(value)) return value[1] || "";
    return value.display_name || value.name || "";
}
function fmtDate(value) {
    if (!value) return "";
    if (value.toFormat) return value.toFormat("yyyy-MM-dd");
    return String(value).slice(0, 10);
}
function fmtNum(value) {
    return (value || 0).toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

export class EsyMovePreviewPopover extends Component {
    static template = "esy_move_hover_preview.Popover";
    static props = { entry: Object, labels: Object, close: { type: Function, optional: true } };
}

export class EsyMovePreviewField extends Component {
    static template = "esy_move_hover_preview.Field";
    static props = { ...standardFieldProps };
    setup() {
        this.popover = usePopover(EsyMovePreviewPopover, { position: "left" });
    }
    get labelPreview() {
        return _t("Preview");
    }
    get labelHoverTitle() {
        return _t("Hover to preview the entry");
    }
    buildLabels() {
        return {
            reference: _t("Reference"),
            accountingDate: _t("Accounting Date"),
            journal: _t("Journal"),
            account: _t("Account"),
            partner: _t("Partner"),
            label: _t("Label"),
            debit: _t("Debit"),
            credit: _t("Credit"),
            total: _t("Total"),
        };
    }
    buildEntry() {
        const parent = this.props.record._parentRecord;
        const data = parent ? parent.data : {};
        const lines = (data.line_ids && data.line_ids.records ? data.line_ids.records : [this.props.record]).map((r) => ({
            account: displayName(r.data.account_id),
            partner: displayName(r.data.partner_id),
            name: r.data.name || "",
            debit: fmtNum(r.data.debit),
            credit: fmtNum(r.data.credit),
        }));
        return {
            name: data.name || _t("Draft Entry"),
            ref: data.ref || "",
            date: fmtDate(data.date),
            journal: displayName(data.journal_id),
            lines,
            totalDebit: fmtNum(lines.reduce((s, l) => s + (parseFloat(String(l.debit).replace(/,/g, "")) || 0), 0)),
            totalCredit: fmtNum(lines.reduce((s, l) => s + (parseFloat(String(l.credit).replace(/,/g, "")) || 0), 0)),
        };
    }
    onMouseEnter(ev) {
        this.popover.open(ev.currentTarget, { entry: this.buildEntry(), labels: this.buildLabels() });
    }
    onMouseLeave() {
        this.popover.close();
    }
}

export const esyMovePreviewField = {
    component: EsyMovePreviewField,
    displayName: _t("Entry Preview on Hover"),
    supportedTypes: ["char"],
};
registry.category("fields").add("esy_move_preview", esyMovePreviewField);
