# 2026 Moval Agroingeniería
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl.html)

{
    "name": "DECA - Fleet",
    "summary": "Link fleet vehicles to DECA transport documents",
    "version": "18.0.1.0.0",
    "category": "Localization/Spain",
    "website": "https://www.moval.es",
    "author": "Moval Agroingeniería",
    "maintainers": ["Moval Agroingeniería"],
    "license": "AGPL-3",
    "depends": [
        "fleet",
        "l10n_es_deca",
    ],
    "data": [
        "security/ir.model.access.csv",
        "security/fleet_vehicle_security.xml",
        "views/fleet_vehicle_views.xml",
        "views/deca_document_views.xml",
        "views/deca_version_views.xml",
    ],
}
