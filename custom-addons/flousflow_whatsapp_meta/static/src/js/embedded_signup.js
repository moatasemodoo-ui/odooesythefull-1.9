/** @odoo-module **/

import { Component, onWillStart, useState } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { _t } from "@web/core/l10n/translation";

const FB_SDK_URL = "https://connect.facebook.net/en_US/sdk.js";

function loadFacebookSdk() {
    if (window.FB) {
        return Promise.resolve();
    }
    if (loadFacebookSdk.promise) {
        return loadFacebookSdk.promise;
    }
    loadFacebookSdk.promise = new Promise((resolve, reject) => {
        const script = document.createElement("script");
        script.src = FB_SDK_URL;
        script.async = true;
        script.defer = true;
        script.crossOrigin = "anonymous";
        script.onload = () => resolve();
        script.onerror = () =>
            reject(new Error(_t("The Meta SDK could not be loaded. Check your internet connection and try again.")));
        document.head.appendChild(script);
        // The SDK calls window.fbAsyncInit when it is ready.
        const previousInit = window.fbAsyncInit;
        window.fbAsyncInit = () => {
            if (previousInit) {
                previousInit();
            }
            resolve();
        };
        // If fbAsyncInit already fired before we installed the hook,
        // the onload above still resolves; this timeout is only a
        // safety net so the button never hangs forever.
        setTimeout(() => {
            if (window.FB) {
                resolve();
            }
        }, 15000);
    });
    return loadFacebookSdk.promise;
}

export class MetaEmbeddedSignup extends Component {
    static template = "flousflow_whatsapp_meta.EmbeddedSignup";
    static props = { action: { type: Object, optional: true }, "*": true };

    setup() {
        this.orm = useService("orm");
        this.notification = useService("notification");
        this.action = useService("action");
        this.state = useState({
            loading: true,
            launching: false,
            error: "",
            connectedPhone: "",
            numberId: this.props.action?.params?.number_id || false,
        });
        this.settings = null;
        // Filled by Meta's sessionInfoListener during signup: the
        // WhatsApp Business Account and Phone Number the admin picked
        // in the Meta dialog. complete_embedded_signup needs both.
        this.signupInfo = { waba_id: "", phone_number_id: "" };
        onWillStart(async () => {
            try {
                this.settings = await this.orm.call(
                    "flousflow.whatsapp.meta.embedded.signup",
                    "get_embedded_signup_settings",
                    []
                );
            } catch (error) {
                this.state.error =
                    error?.data?.message || error?.message ||
                    _t("The Meta Embedded Signup settings could not be loaded.");
            } finally {
                this.state.loading = false;
            }
        });
    }

    onSessionInfo(response) {
        // Meta calls this while the admin picks a business and number
        // in the signup dialog.
        if (response?.waba_id) {
            this.signupInfo.waba_id = response.waba_id;
        }
        if (response?.phone_number_id) {
            this.signupInfo.phone_number_id = response.phone_number_id;
        }
    }

    async completeSignup(code) {
        const result = await this.orm.call(
            "flousflow.whatsapp.meta.embedded.signup",
            "complete_embedded_signup",
            [code, this.signupInfo.waba_id, this.signupInfo.phone_number_id]
        );
        this.state.connectedPhone = result?.phone_number || "";
        this.notification.add(_t("WhatsApp account connected successfully."), {
            type: "success",
        });
    }

    // Button label via _t() (not literals in the template) so it is
    // translatable: "Waiting for Meta…" while the signup dialog is
    // launching, "Connect WhatsApp via Meta" otherwise.
    signupButtonLabel() {
        return this.state.launching ? _t("Waiting for Meta…") : _t("Connect WhatsApp via Meta");
    }

    async launchSignup() {
        if (this.state.launching || !this.settings) {
            return;
        }
        this.state.launching = true;
        this.state.error = "";
        try {
            await loadFacebookSdk();
            window.FB.init({
                appId: this.settings.app_id,
                autoLogAppEvents: true,
                xfbml: false,
                version: this.settings.graph_api_version || "v27.0",
            });
            window.FB.login(
                async (response) => {
                    try {
                        const code = response?.authResponse?.code;
                        if (!code) {
                            this.state.error = _t(
                                "The Meta signup was cancelled or did not return an authorization code."
                            );
                            return;
                        }
                        if (!this.signupInfo.waba_id || !this.signupInfo.phone_number_id) {
                            this.state.error = _t(
                                "Meta did not report the WhatsApp Business Account and Phone Number. Close the dialog and try again, or enter the Meta Phone Number ID manually on the number form."
                            );
                            return;
                        }
                        await this.completeSignup(code);
                    } catch (error) {
                        this.state.error =
                            error?.data?.message || error?.message ||
                            _t("The WhatsApp account could not be connected.");
                    } finally {
                        this.state.launching = false;
                    }
                },
                {
                    config_id: this.settings.config_id,
                    response_type: "code",
                    override_default_response_type: true,
                    extras: {
                        setup: {},
                        sessionInfoListener: (response) => this.onSessionInfo(response),
                    },
                }
            );
        } catch (error) {
            this.state.error =
                error?.message || _t("The Meta signup could not be started.");
            this.state.launching = false;
        }
    }

    async openNumber() {
        if (!this.state.numberId) {
            return;
        }
        await this.action.doAction({
            type: "ir.actions.act_window",
            name: _t("WhatsApp Numbers"),
            res_model: "flousflow.whatsapp.number",
            res_id: this.state.numberId,
            view_mode: "form",
        });
    }
}

registry.category("actions").add("flousflow_whatsapp_meta.embedded_signup", MetaEmbeddedSignup);
