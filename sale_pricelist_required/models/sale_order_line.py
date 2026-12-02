# 2026 Moval Agroingeniería
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl.html)

from odoo import api, fields, models


class SaleOrderLine(models.Model):
    _inherit = "sale.order.line"

    missing_pricelist_rule = fields.Boolean(
        compute="_compute_pricelist_line_warnings",
        store=False,
    )
    zero_catalog_pricelist_price = fields.Boolean(
        compute="_compute_pricelist_line_warnings",
        store=False,
    )
    pricelist_price_pending = fields.Boolean(
        compute="_compute_pricelist_price_pending", store=True
    )

    @api.depends(
        "product_id",
        "product_id.list_price",
        "product_id.price_extra",
        "product_no_variant_attribute_value_ids.price_extra",
        "product_uom_qty",
        "product_uom",
        "price_unit",
        "technical_price_unit",
        "display_type",
        "is_downpayment",
        "combo_item_id",
        "order_id.pricelist_id",
        "order_id.pricelist_id.warn_missing_price",
        "order_id.date_order",
        "order_id.company_id",
        "order_id.currency_id",
        "order_id.state",
    )
    def _compute_pricelist_line_warnings(self):
        for line in self:
            line.missing_pricelist_rule = False
            line.zero_catalog_pricelist_price = False
            if (
                line.order_id.state not in ("draft", "sent")
                or not line.order_id.pricelist_price_required
                or not line._is_pricelist_product_line()
                or (line.price_unit and line._has_manual_quotation_price())
            ):
                continue
            rule_id = line._get_quotation_pricelist_rule()
            line.missing_pricelist_rule = not rule_id
            if rule_id and not line.price_unit:
                rule = self.env["product.pricelist.item"].browse(rule_id)
                line.zero_catalog_pricelist_price = line._uses_zero_catalog_price(rule)

    def _uses_zero_catalog_price(self, rule):
        self.ensure_one()
        if (
            rule.applied_on != "3_global"
            or rule.base != "list_price"
            or rule.compute_price not in ("formula", "percentage")
        ):
            return False
        line = self.with_company(self.order_id.company_id)
        product = line.product_id.with_context(**line._get_product_price_context())
        uom = line.product_uom or product.uom_id
        date = line._get_order_date()
        if product._price_compute("list_price", uom=uom, date=date)[product.id]:
            return False
        return not rule.with_env(line.env)._compute_price(
            product,
            quantity=line.product_uom_qty or 1.0,
            uom=uom,
            date=date,
            currency=line.currency_id,
        )

    def _has_manual_quotation_price(self):
        self.ensure_one()
        return self.price_unit != self.technical_price_unit

    @api.depends("price_unit", "missing_pricelist_rule")
    def _compute_pricelist_price_pending(self):
        for line in self:
            line.pricelist_price_pending = bool(
                not line.price_unit and line.missing_pricelist_rule
            )

    def _has_missing_pricelist_rule(self):
        """Check whether this product line lacks an applicable pricelist rule."""
        return (
            self.order_id.pricelist_price_required
            and self._is_pricelist_product_line()
            and not self._get_quotation_pricelist_rule()
        )

    def _is_pricelist_product_line(self):
        self.ensure_one()
        return bool(
            self.product_id
            and not (self.display_type or self.is_downpayment or self.combo_item_id)
            and not self._is_not_sellable_line()
        )

    @api.model_create_multi
    def create(self, vals_list):
        explicit_prices = [
            bool(vals.get("price_unit")) and "technical_price_unit" not in vals
            for vals in vals_list
        ]
        lines = super().create(vals_list)
        manual_lines = lines.browse(
            line.id
            for line, explicit_price in zip(lines, explicit_prices)
            if explicit_price
            and line.state in ("draft", "sent")
            and line._has_missing_pricelist_rule()
        )
        if manual_lines:
            # Odoo precomputes the technical price from explicitly provided prices.
            manual_lines.with_context(
                sale_write_from_compute=True
            ).technical_price_unit = 0.0
        return lines

    def _get_quotation_pricelist_rule(self):
        self.ensure_one()
        pricelist = self.order_id.pricelist_id
        if not pricelist:
            return False
        return pricelist.with_company(self.order_id.company_id)._get_product_rule(
            self.product_id,
            self.product_uom_qty or 1.0,
            uom=self.product_uom,
            date=self._get_order_date(),
            currency=self.order_id.currency_id,
        )

    def _reset_price_unit(self):
        self.ensure_one()
        pricing_line = self._get_linked_line() if self.combo_item_id else self
        if (
            self.order_id.state in ("draft", "sent")
            and pricing_line
            and pricing_line._has_missing_pricelist_rule()
        ):
            self.update({"price_unit": 0.0, "technical_price_unit": 0.0})
            return None
        return super()._reset_price_unit()

    def _refresh_pricelist_prices(self, restore_zero_overrides=False):
        lines_to_update = self
        for combo in self.filtered(lambda line: line.product_type == "combo"):
            lines_to_update |= combo._get_linked_lines().filtered("combo_item_id")
        lines_to_update.invalidate_recordset(
            [
                "missing_pricelist_rule",
                "zero_catalog_pricelist_price",
                "pricelist_item_id",
            ]
        )
        lines = lines_to_update.filtered(
            lambda line: not line._has_manual_quotation_price()
            or (restore_zero_overrides and line.price_unit == 0.0)
        )
        if restore_zero_overrides:
            lines = lines.with_context(force_price_recomputation=True)
        lines._compute_price_unit()
        lines.filtered(lambda line: not line.qty_invoiced)._compute_discount()
        self.order_id.invalidate_recordset(["missing_pricelist_warning"])

    @api.onchange("price_unit")
    def _onchange_restore_zero_pricelist_price(self):
        self.filtered(
            lambda line: line.order_id.state == "draft"
            and line.order_id.pricelist_price_required
            and not line.order_id.locked
            and not line.price_unit
            and line._is_pricelist_product_line()
            and line._get_quotation_pricelist_rule()
        )._refresh_pricelist_prices(restore_zero_overrides=True)
