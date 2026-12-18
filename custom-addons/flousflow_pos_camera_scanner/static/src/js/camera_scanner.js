/** @odoo-module **/

import { patch } from "@web/core/utils/patch";
import { useService } from "@web/core/utils/hooks";
import { scanBarcode } from "@web/core/barcode/barcode_dialog";
import { Navbar } from "@point_of_sale/app/components/navbar/navbar";

patch(Navbar.prototype, {
    setup() {
        super.setup(...arguments);
        this.flousFlowBarcodeReader = useService("barcode_reader");
        this.flousFlowNotification = useService("notification");
    },

    async onFlousFlowCameraScan() {
        try {
            const barcode = await scanBarcode(this.env, "environment");
            if (barcode) {
                await this.flousFlowBarcodeReader.scan(barcode);
            }
        } catch (error) {
            this.flousFlowNotification.add(
                error?.message || "تعذر تشغيل ماسح الباركود. تحقق من صلاحية الكاميرا.",
                { type: "warning" }
            );
        }
    },
});
