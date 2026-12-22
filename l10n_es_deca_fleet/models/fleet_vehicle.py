# 2026 Moval Agroingeniería
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl.html)

from odoo import fields, models


class FleetVehicle(models.Model):
    _inherit = "fleet.vehicle"

    is_trailer = fields.Boolean(
        default=False,
        tracking=True,
        help="Mark this vehicle if it represents a trailer.",
    )
