# 2026 Moval Agroingeniería
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl.html)

from odoo import fields, models


class DecaVersion(models.Model):
    _inherit = "deca.version"

    fleet_vehicle_id = fields.Many2one(
        "fleet.vehicle",
        ondelete="set null",
    )
    fleet_vehicle_name = fields.Char(string="Fleet Vehicle Snapshot")
    fleet_trailer_id = fields.Many2one(
        "fleet.vehicle",
        ondelete="set null",
    )
    fleet_trailer_name = fields.Char(string="Fleet Trailer Snapshot")
