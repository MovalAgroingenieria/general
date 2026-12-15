# -*- coding: utf-8 -*-
# 2026 Moval Agroingeniería
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl.html).

from odoo import models, api


class LawAnalysis(models.Model):
    _name = "law.analysis.edar.import"
    _description = "Law Analysis EDAR Import"
    _inherit = ["moval.external.app.screen.abstract"]

    APP_SLUG = "analiticas-aguas-edar"

    @api.model
    def _get_form_view_xmlid(self):
        xmlname = "law_water_quality_edar_analytics_import." \
                  "law_water_quality_edar_analytics_import_home"
        return xmlname

    @api.model
    def _get_app_url_with_ticket(self, app_slug, extra_params=None):
        # The app serves several Odoo instances: "db" tells it which
        # configured instance must redeem the ticket.
        params = dict(extra_params or {})
        params.setdefault("db", self.env.cr.dbname)
        return super(LawAnalysis, self)._get_app_url_with_ticket(
            app_slug, extra_params=params)
