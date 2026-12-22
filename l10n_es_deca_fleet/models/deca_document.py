# 2026 Moval Agroingeniería
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl.html)

from odoo import api, fields, models
from odoo.exceptions import UserError, ValidationError

FLEET_VERSION_SNAPSHOT_FIELDS = [
    "fleet_vehicle_id",
    "fleet_vehicle_name",
    "fleet_trailer_id",
    "fleet_trailer_name",
]

FLEET_DOCUMENT_FIELDS = set(FLEET_VERSION_SNAPSHOT_FIELDS) | {
    "vehicle_plate",
    "trailer_plate",
}


class DecaDocument(models.Model):
    _inherit = "deca.document"
    _check_company_auto = True

    fleet_vehicle_id = fields.Many2one(
        "fleet.vehicle",
        domain=[("is_trailer", "=", False)],
        check_company=True,
        help="Selecting a fleet vehicle copies its current license plate.",
        ondelete="set null",
        tracking=True,
    )
    fleet_vehicle_name = fields.Char(
        string="Fleet Vehicle Snapshot",
        copy=False,
        readonly=True,
        tracking=True,
    )
    fleet_trailer_id = fields.Many2one(
        "fleet.vehicle",
        domain=[("is_trailer", "=", True)],
        check_company=True,
        help="Selecting a fleet trailer copies its current license plate.",
        ondelete="set null",
        tracking=True,
    )
    fleet_trailer_name = fields.Char(
        string="Fleet Trailer Snapshot",
        copy=False,
        readonly=True,
        tracking=True,
    )

    @api.constrains("fleet_vehicle_id", "fleet_trailer_id")
    def _check_fleet_vehicle_types(self):
        self._validate_fleet_vehicle_types()

    @api.constrains("company_id", "driver_partner_id")
    def _check_driver_company(self):
        for record in self:
            driver_company = record.driver_partner_id.company_id
            if driver_company and driver_company != record.company_id:
                raise ValidationError(
                    self.env._(
                        "The driver must belong to the same company as the "
                        "DECA or be a shared contact."
                    )
                )

    @api.onchange("fleet_trailer_id")
    def _onchange_fleet_trailer_id(self):
        for record in self:
            record.trailer_plate = (
                record.fleet_trailer_id.license_plate
                if record.fleet_trailer_id
                else False
            )
            record.fleet_trailer_name = (
                record.fleet_trailer_id.display_name
                if record.fleet_trailer_id
                else False
            )

    @api.onchange("fleet_vehicle_id")
    def _onchange_fleet_vehicle_id(self):
        for record in self:
            record.vehicle_plate = (
                record.fleet_vehicle_id.license_plate
                if record.fleet_vehicle_id
                else False
            )
            record.fleet_vehicle_name = (
                record.fleet_vehicle_id.display_name
                if record.fleet_vehicle_id
                else False
            )
            driver = record.fleet_vehicle_id.driver_id
            if driver:
                record.driver_partner_id = driver
                record.driver_name = driver.name
                record.driver_vat = driver.vat

    @api.model_create_multi
    def create(self, vals_list):
        prepared_vals_list = [self._prepare_fleet_values(vals) for vals in vals_list]
        return super().create(prepared_vals_list)

    def write(self, vals):
        if vals.get("state") == "draft":
            versioned_documents = self.filtered(
                lambda record: record.version_ids and record.state != "draft"
            )
            if versioned_documents and not vals.get("pending_revision_reason"):
                raise UserError(
                    self.env._(
                        "A DECA with issued versions can only be reopened "
                        "with a revision reason."
                    )
                )
        if FLEET_DOCUMENT_FIELDS.intersection(vals):
            locked_documents = self.filtered(
                lambda record: record.version_ids
                and (record.state != "draft" or not record.pending_revision_reason)
            )
            if locked_documents:
                raise UserError(
                    self.env._(
                        "Vehicle and trailer data on an issued DECA can only "
                        "be changed after starting a revision."
                    )
                )
        return super().write(self._prepare_fleet_values(vals))

    def _build_version_vals(self, reason):
        vals = super()._build_version_vals(reason)
        for field_name in FLEET_VERSION_SNAPSHOT_FIELDS:
            value = self[field_name]
            if self._fields[field_name].type == "many2one":
                value = value.id or False
            vals[field_name] = value
        return vals

    def _check_issue_values(self):
        result = super()._check_issue_values()
        self._validate_fleet_vehicle_types()
        return result

    def _prepare_fleet_values(self, vals):
        prepared_vals = dict(vals)
        fleet_values = (
            ("fleet_vehicle_id", "vehicle_plate", "fleet_vehicle_name"),
            ("fleet_trailer_id", "trailer_plate", "fleet_trailer_name"),
        )
        for vehicle_field, plate_field, name_field in fleet_values:
            if vehicle_field not in prepared_vals:
                continue
            vehicle = self.env["fleet.vehicle"].browse(prepared_vals[vehicle_field])
            prepared_vals[plate_field] = vehicle.license_plate or False
            prepared_vals[name_field] = vehicle.display_name or False
        return prepared_vals

    def _validate_fleet_vehicle_types(self):
        for record in self:
            if record.fleet_vehicle_id.is_trailer:
                raise ValidationError(
                    self.env._("The DECA vehicle cannot be marked as a trailer.")
                )
            if record.fleet_trailer_id and not record.fleet_trailer_id.is_trailer:
                raise ValidationError(
                    self.env._(
                        "The selected DECA trailer must be marked as a "
                        "trailer in Fleet."
                    )
                )
