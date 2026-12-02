=======================
Sales Pricelist Control
=======================

This module lets sales teams enable price checks on individual pricelists.
When a product has no applicable rule, Odoo highlights the quotation line,
shows a warning and sets the automatic unit price to zero.

Configuration
=============

Open a pricelist in Sales and enable **Warn if no price exists in pricelist**.
The option is disabled by default.

Usage
=====

* Save unfinished quotations as drafts while you review their prices.
* Add an applicable rule or enter a non-zero manual price before confirming.
  A rule that explicitly sets a zero price is valid.
* Use **Update Pricelist Prices** to apply current rules to an existing
  quotation. Manually entered non-zero prices are preserved.

Credits
=======

Developed by `Moval Agroingeniería <https://www.moval.es>`_.
