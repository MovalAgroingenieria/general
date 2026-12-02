# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl.html).

from odoo import api, models


class ProductPricelistItem(models.Model):
    _inherit = "product.pricelist.item"

    @api.model_create_multi
    def create(self, vals_list):
        self.env["sale.order.line"].flush_model(["pricelist_price_pending"])
        items = super().create(vals_list)
        items._restore_pending_quotation_prices()
        return items

    def write(self, vals):
        self.env["sale.order.line"].flush_model(["pricelist_price_pending"])
        applicability_fields = {
            "pricelist_id",
            "applied_on",
            "display_applied_on",
            "product_id",
            "product_tmpl_id",
            "categ_id",
            "min_quantity",
            "date_start",
            "date_end",
        }
        affected_lines = self.env["sale.order.line"]
        if applicability_fields.intersection(vals):
            affected_lines = self._get_quotation_lines_using_rules()
        result = super().write(vals)
        affected_lines.filtered(
            lambda line: line._has_missing_pricelist_rule()
        )._refresh_pricelist_prices()
        self._restore_pending_quotation_prices()
        return result

    def unlink(self):
        affected_lines = self._get_quotation_lines_using_rules()
        result = super().unlink()
        affected_lines.filtered(
            lambda line: line._has_missing_pricelist_rule()
        )._refresh_pricelist_prices()
        return result

    def _get_editable_pricelist_lines(self, extra_domain):
        # A rule editor may not have access to every quotation using that pricelist.
        return (
            self.env["sale.order.line"]
            .sudo()
            .search(
                [
                    ("order_id.pricelist_id", "in", self.pricelist_id.ids),
                    ("order_id.pricelist_id.warn_missing_price", "=", True),
                    ("state", "=", "draft"),
                    ("order_id.locked", "=", False),
                    ("product_id", "!=", False),
                    ("display_type", "=", False),
                    ("is_downpayment", "=", False),
                ]
                + extra_domain
            )
        )

    def _get_quotation_lines_using_rules(self):
        rule_ids = set(self.ids)
        return self._get_editable_pricelist_lines([]).filtered(
            lambda line: not line._has_manual_quotation_price()
            and line._is_pricelist_product_line()
            and line._get_quotation_pricelist_rule() in rule_ids
        )

    def _restore_pending_quotation_prices(self):
        lines = self._get_editable_pricelist_lines(
            [
                ("pricelist_price_pending", "=", True),
                ("price_unit", "=", 0.0),
            ]
        )
        lines.filtered(
            lambda line: not line._has_missing_pricelist_rule()
        )._refresh_pricelist_prices(restore_zero_overrides=True)
