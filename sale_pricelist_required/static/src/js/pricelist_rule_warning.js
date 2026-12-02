/** @odoo-module **/

import { Component, useEffect, xml } from "@odoo/owl";
import { AlertDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { standardWidgetProps } from "@web/views/widgets/standard_widget_props";

class PricelistRuleWarning extends Component {
    static template = xml`<span hidden="hidden" t-att-data-warning="warning"
                          t-att-data-affected-line-count="affectedLineCount"/>`;
    static props = { ...standardWidgetProps };

    setup() {
        this.dialog = useService("dialog");
        useEffect(
            (warning, count) => {
                const previousCount = this.previousAffectedLineCount;
                this.previousAffectedLineCount = count;
                if (!warning || count < previousCount) {
                    return;
                }
                let closeWarning;
                const showWarning = () => {
                    closeWarning = this.dialog.add(AlertDialog, {
                        title: _t("Pricelist warning"),
                        body: warning,
                    });
                };
                if (!document.body.classList.contains("modal-open")) {
                    showWarning();
                    return () => closeWarning?.();
                }
                // Odoo removes this class when the last selector dialog closes.
                const observer = new MutationObserver(() => {
                    if (!document.body.classList.contains("modal-open")) {
                        observer.disconnect();
                        showWarning();
                    }
                });
                observer.observe(document.body, {
                    attributes: true,
                    attributeFilter: ["class"],
                });
                return () => {
                    observer.disconnect();
                    closeWarning?.();
                };
            },
            () => [this.warning, this.affectedLineCount]
        );
    }

    get warning() {
        return this.props.record.data.missing_pricelist_warning || "";
    }

    get affectedLineCount() {
        const lines = this.props.record.data.order_line?.records || [];
        return lines.filter(
            (line) => line.data.missing_pricelist_rule || line.data.zero_catalog_pricelist_price
        ).length;
    }
}

registry.category("view_widgets").add("pricelist_rule_warning", {
    component: PricelistRuleWarning,
});
