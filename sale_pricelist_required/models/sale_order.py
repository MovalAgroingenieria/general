# 2026 Moval Agroingeniería
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl.html)

from odoo import api, fields, models


class SaleOrder(models.Model):
    _inherit = "sale.order"

    pricelist_warning_enabled = fields.Boolean(compute="_compute_pricelist_warning_enabled")
    missing_pricelist_warning = fields.Char(compute="_compute_missing_pricelist_warning")

    @api.depends(
        "state",
        "company_id",
        "pricelist_id",
        "pricelist_id.active",
        "pricelist_id.sequence",
        "pricelist_id.country_group_ids",
    )
    def _compute_pricelist_warning_enabled(self):
        self.pricelist_warning_enabled = False
        quotations = self.filtered(
            lambda order: order.state in ("draft", "sent") and order.pricelist_id
        )
        for company, orders in quotations.grouped("company_id").items():
            pricelists = self.env["product.pricelist"].with_company(
                company or self.env.company
            ).with_context(country_code=False)
            default_pricelist = pricelists._get_country_pricelist_multi([])[False]
            for order in orders:
                order.pricelist_warning_enabled = order.pricelist_id != default_pricelist

    @api.depends("pricelist_id", "order_line.missing_pricelist_rule", "order_line.product_id")
    @api.depends_context("lang")
    def _compute_missing_pricelist_warning(self):
        for order in self:
            products = order.order_line.filtered("missing_pricelist_rule").product_id
            order.missing_pricelist_warning = (
                self.env._(
                    "The product %(product)s has no price defined in pricelist "
                    "%(pricelist)s. Review the pricelist before continuing",
                    product=", ".join(products.mapped("display_name")),
                    pricelist=order.pricelist_id.display_name,
                )
                if products
                else False
            )

    def _confirmation_error_message(self):
        error = super()._confirmation_error_message()
        if error:
            return error
        self.invalidate_recordset(
            ["pricelist_warning_enabled", "missing_pricelist_warning"], flush=False
        )
        self.order_line.invalidate_recordset(["missing_pricelist_rule"], flush=False)
        return self.missing_pricelist_warning
