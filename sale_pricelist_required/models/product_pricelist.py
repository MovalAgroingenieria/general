# Copyright 2026 Moval Agroingeniería
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl.html).

from odoo import fields, models


class ProductPricelist(models.Model):
    _inherit = "product.pricelist"

    warn_missing_price = fields.Boolean(
        string="Warn if no price exists in pricelist",
        default=False,
        help="Warn about missing sale prices and require a pricelist rule "
        "or a manual price before confirming a quotation.",
    )
