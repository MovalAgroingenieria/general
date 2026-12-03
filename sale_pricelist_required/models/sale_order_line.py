# 2026 Moval Agroingeniería
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl.html)

from odoo import api, fields, models


class SaleOrderLine(models.Model):
    _inherit = "sale.order.line"

    missing_pricelist_rule = fields.Boolean(compute="_compute_missing_pricelist_rule")

    @api.depends(
        "product_id",
        "product_uom_qty",
        "product_uom",
        "display_type",
        "is_downpayment",
        "combo_item_id",
        "order_id.pricelist_id",
        "order_id.pricelist_warning_enabled",
        "order_id.date_order",
        "order_id.company_id",
    )
    def _compute_missing_pricelist_rule(self):
        for line in self:
            line.missing_pricelist_rule = bool(
                line.order_id.pricelist_warning_enabled
                and line.product_id
                and not (line.display_type or line.is_downpayment or line.combo_item_id)
                and not line._is_not_sellable_line()
                and not line.order_id.pricelist_id.with_company(
                    line.order_id.company_id or self.env.company
                )._get_product_rule(
                    line.product_id,
                    quantity=line.product_uom_qty or 1.0,
                    uom=line.product_uom,
                    date=line._get_order_date(),
                )
            )
