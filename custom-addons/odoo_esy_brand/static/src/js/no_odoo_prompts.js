/** @odoo-module **/

import { MessagingMenu } from "@mail/core/public_web/messaging_menu";
import { patch } from "@web/core/utils/patch";

// Owner order (repeated 2026-12-11): no Odoo promotional prompts in
// Discuss — neither "Install Odoo" (PWA) nor "Turn on notifications"
// (push permission). Both are frontend-generated standalone messages
// in the notifications tab; disabling their two gates removes them
// for every user in every database carrying the brand module.
patch(MessagingMenu.prototype, {
    get canPromptToInstall() {
        return false;
    },
    get shouldAskPushPermission() {
        return false;
    },
});
