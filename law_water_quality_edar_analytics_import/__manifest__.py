# -*- coding: utf-8 -*-
# 2026 Moval Agroingeniería
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl.html).

{
    "name": "Law Water Quality: EDAR Analytics Import",
    "summary": "A tool to import EDAR water analytics from PDF reports",
    "version": '10.0.1.0.0',
    "category": "Laboratory Analysis for Waters",
    "website": "http://www.moval.es",
    "author": "Moval Agroingeniería",
    "license": "AGPL-3",
    "depends": [
        "law_water_quality",
        "moval_external_apps_iframe",
    ],
    "data": [
        "security/ir.model.access.csv",
        "views/resources.xml",
        "views/law_water_quality_menus.xml",
        "views/law_analysis_edar_import_view.xml",
        "views/law_analysis_edar_import_actions.xml",
    ],
    "post_init_hook": "post_init_hook",
    "installable": True,
    "application": False,
}
