# 2026 Moval Agroingeniería
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl.html)

from odoo import api, fields, models


class SaleOrder(models.Model):
    _inherit = "sale.order"

    pricelist_price_required = fields.Boolean(related="pricelist_id.warn_missing_price")
    missing_pricelist_warning = fields.Char(
        compute="_compute_missing_pricelist_warning",
        store=False,
    )

    @api.depends(
        "order_line",
        "order_line.product_id",
        "order_line.product_uom_qty",
        "order_line.product_uom",
        "order_line.price_unit",
        "order_line.technical_price_unit",
        "order_line.display_type",
        "order_line.is_downpayment",
        "order_line.zero_catalog_pricelist_price",
        "pricelist_id",
        "pricelist_id.warn_missing_price",
        "date_order",
        "company_id",
        "currency_id",
        "state",
    )
    def _compute_missing_pricelist_warning(self):
        for record in self:
            warnings = []
            if record.state in ("draft", "sent") and record.pricelist_price_required:
                affected_lines = record.order_line.filtered("missing_pricelist_rule")
                if affected_lines:
                    products = ", ".join(
                        affected_lines.mapped("product_id.display_name")
                    )
                    warnings.append(
                        self.env._(
                            "The product %(product)s has no price defined in pricelist "
                            "%(pricelist)s. Review the pricelist before continuing",
                            product=products,
                            pricelist=record.pricelist_id.display_name,
                        )
                    )
                zero_catalog_lines = record.order_line.filtered(
                    "zero_catalog_pricelist_price"
                )
                if zero_catalog_lines:
                    warnings.append(
                        self.env._(
                            "The sales price of %(products)s is zero. "
                            "Review it or enter a price manually.",
                            products=", ".join(
                                zero_catalog_lines.mapped("product_id.display_name")
                            ),
                        )
                    )
            record.missing_pricelist_warning = (
                "\n\n".join(warnings) if warnings else False
            )

    def _refresh_pricelist_prices(self, restore_zero_overrides=False):
        lines = self.order_line.filtered(lambda line: line._is_pricelist_product_line())
        lines._refresh_pricelist_prices(restore_zero_overrides=restore_zero_overrides)

    @api.onchange("pricelist_id", "date_order", "company_id")
    def _onchange_refresh_pricelist_prices(self):
        self.filtered(
            lambda order: order.state in ("draft", "sent")
            and order.pricelist_price_required
        )._refresh_pricelist_prices()

    def write(self, vals):
        if not {"pricelist_id", "date_order", "company_id", "partner_id"}.intersection(
            vals
        ):
            return super().write(vals)
        previous = {
            order.id: (order.pricelist_id, order.date_order, order.company_id)
            for order in self
            if order.state in ("draft", "sent")
        }
        result = super().write(vals)
        for order in self:
            old = previous.get(order.id)
            if (
                old
                and order.state in ("draft", "sent")
                and order.pricelist_price_required
                and old != (order.pricelist_id, order.date_order, order.company_id)
            ):
                order._refresh_pricelist_prices()
        return result

    def action_check_pricelist_rules(self):
        self.ensure_one()
        if self.state in ("draft", "sent") and self.pricelist_price_required:
            self._refresh_pricelist_prices(restore_zero_overrides=True)
        return {"type": "ir.actions.client", "tag": "reload"}

    def _confirmation_error_message(self):
        error = super()._confirmation_error_message()
        if error or not self.pricelist_price_required:
            return error

        unresolved_lines = self.order_line.filtered(
            lambda line: not (line.price_unit and line._has_manual_quotation_price())
            and line._has_missing_pricelist_rule()
        )
        if unresolved_lines:
            return self.env._(
                "You cannot confirm this quotation. The following products have no "
                "applicable rule in pricelist %(pricelist)s: %(products)s. "
                "Add a rule or enter a non-zero manual price.",
                pricelist=self.pricelist_id.display_name,
                products=", ".join(unresolved_lines.product_id.mapped("display_name")),
            )
        return False
