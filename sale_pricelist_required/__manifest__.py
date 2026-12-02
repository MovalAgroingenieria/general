# Copyright 2026 Moval Agroingeniería
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl.html).

{
    "name": "Sales Pricelist Control",
    "summary": "Warn about missing prices and validate quotations before confirmation",
    "version": "18.0.1.0.0",
    "category": "Sales/Sales",
    "website": "https://www.moval.es",
    "author": "Moval Agroingeniería",
    "license": "AGPL-3",
    "depends": ["sale"],
    "data": [
        "views/product_pricelist_views.xml",
        "views/sale_order_views.xml",
    ],
    "assets": {
        "web.assets_backend": [
            "sale_pricelist_required/static/src/js/pricelist_rule_warning.js",
        ],
    },
}
