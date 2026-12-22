# 2026 Moval Agroingeniería
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl.html)

from odoo.exceptions import UserError, ValidationError
from odoo.tests import Form, TransactionCase


class TestDecaDocumentFleet(TransactionCase):
    # pylint: disable=invalid-name
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        brand = cls.env["fleet.vehicle.model.brand"].create(
            {"name": "DECA Fleet Test"}
        )
        vehicle_model = cls.env["fleet.vehicle.model"].create(
            {
                "name": "DECA Fleet Test",
                "brand_id": brand.id,
            }
        )
        cls.vehicle = cls.env["fleet.vehicle"].create(
            {
                "model_id": vehicle_model.id,
                "license_plate": "DECA-001",
            }
        )
        cls.other_vehicle = cls.env["fleet.vehicle"].create(
            {
                "model_id": vehicle_model.id,
                "license_plate": "DECA-003",
            }
        )
        cls.trailer = cls.env["fleet.vehicle"].create(
            {
                "model_id": vehicle_model.id,
                "license_plate": "TRAILER-002",
                "is_trailer": True,
            }
        )
        cls.driver = cls.env["res.partner"].create(
            {"name": "DECA Fleet Driver", "vat": "DRIVER-001"}
        )
        cls.other_driver = cls.env["res.partner"].create(
            {"name": "DECA Manual Driver", "vat": "DRIVER-002"}
        )
        cls.company_a = cls.env["res.company"].create(
            {"name": "DECA Fleet Company A"}
        )
        cls.company_b = cls.env["res.company"].create(
            {"name": "DECA Fleet Company B"}
        )
        cls.company_driver = cls.env["res.partner"].create(
            {
                "name": "DECA Company Driver",
                "company_id": cls.company_a.id,
            }
        )
        cls.other_company_driver = cls.env["res.partner"].create(
            {
                "name": "DECA Other Company Driver",
                "company_id": cls.company_b.id,
            }
        )
        cls.shared_driver = cls.env["res.partner"].create(
            {"name": "DECA Shared Company Driver"}
        )
        cls.vehicle_with_driver = cls.env["fleet.vehicle"].create(
            {
                "model_id": vehicle_model.id,
                "license_plate": "DECA-004",
                "driver_id": cls.driver.id,
            }
        )

    def test_driver_company_must_match_document_company(self):
        document = self.env["deca.document"].create(
            {
                "company_id": self.company_a.id,
                "driver_partner_id": self.company_driver.id,
            }
        )

        with self.assertRaises(ValidationError):
            self.env["deca.document"].create(
                {
                    "company_id": self.company_a.id,
                    "driver_partner_id": self.other_company_driver.id,
                }
            )

        with self.assertRaises(ValidationError):
            document.write(
                {"driver_partner_id": self.other_company_driver.id}
            )

        with self.assertRaises(ValidationError):
            document.write({"company_id": self.company_b.id})

    def test_shared_driver_can_be_used_across_companies(self):
        document = self.env["deca.document"].create(
            {
                "company_id": self.company_a.id,
                "driver_partner_id": self.shared_driver.id,
            }
        )
        document.write({"company_id": self.company_b.id})
        self.assertEqual(document.driver_partner_id, self.shared_driver)

    def test_vehicle_prefills_driver_without_reverse_sync(self):
        with Form(self.env["deca.document"]) as form:
            form.fleet_vehicle_id = self.vehicle_with_driver
            self.assertEqual(form.driver_partner_id, self.driver)
            self.assertEqual(form.driver_name, self.driver.name)
            self.assertEqual(form.driver_vat, self.driver.vat)

            form.driver_partner_id = self.other_driver
            self.assertEqual(form.fleet_vehicle_id, self.vehicle_with_driver)
            self.assertEqual(form.driver_partner_id, self.other_driver)

    def test_vehicle_without_driver_does_not_replace_manual_driver(self):
        with Form(self.env["deca.document"]) as form:
            form.driver_partner_id = self.other_driver
            form.fleet_vehicle_id = self.vehicle

        self.assertEqual(form.record.driver_partner_id, self.other_driver)

    def test_selecting_vehicle_and_trailer_copies_their_plates(self):
        with Form(self.env["deca.document"]) as form:
            form.fleet_vehicle_id = self.vehicle
            form.fleet_trailer_id = self.trailer
            self.assertEqual(form.vehicle_plate, self.vehicle.license_plate)
            self.assertEqual(form.trailer_plate, self.trailer.license_plate)

        self.assertEqual(form.record.vehicle_plate, "DECA-001")
        self.assertEqual(form.record.trailer_plate, "TRAILER-002")
        self.assertEqual(form.record.fleet_vehicle_name, self.vehicle.display_name)
        self.assertEqual(form.record.fleet_trailer_name, self.trailer.display_name)

    def test_clearing_vehicle_and_trailer_clears_copied_plates(self):
        with Form(self.env["deca.document"]) as form:
            form.fleet_vehicle_id = self.vehicle
            form.fleet_trailer_id = self.trailer
            form.fleet_vehicle_id = False
            form.fleet_trailer_id = False

        self.assertFalse(form.record.vehicle_plate)
        self.assertFalse(form.record.trailer_plate)

    def test_vehicle_and_trailer_types_are_validated(self):
        with self.assertRaises(ValidationError):
            self.env["deca.document"].create(
                {"fleet_vehicle_id": self.trailer.id}
            )

        with self.assertRaises(ValidationError):
            self.env["deca.document"].create(
                {"fleet_trailer_id": self.vehicle.id}
            )

    def test_issued_vehicle_data_requires_revision(self):
        document = self.env["deca.document"].create(
            {"fleet_vehicle_id": self.vehicle.id}
        )
        # pylint: disable=protected-access
        version = (
            self.env["deca.version"]
            .with_context(deca_version_commit=True)
            .create(document._build_version_vals(False))
        )
        document.write({"state": "issued"})

        with self.assertRaises(UserError):
            document.write({"fleet_vehicle_id": self.trailer.id})

        with self.assertRaises(UserError):
            document.write({"vehicle_plate": "CHANGED"})

        with self.assertRaises(UserError):
            document.write({"state": "draft"})

        revision = self.env["deca.revise"].create(
            {"deca_id": document.id, "reason": "Update transport vehicle"}
        )
        revision.action_confirm()
        document.write({"fleet_vehicle_id": self.other_vehicle.id})
        self.assertEqual(document.vehicle_plate, "DECA-003")
        self.assertEqual(version.vehicle_plate, "DECA-001")

    def test_version_keeps_vehicle_data_when_fleet_changes(self):
        document = self.env["deca.document"].create(
            {
                "fleet_vehicle_id": self.vehicle.id,
                "fleet_trailer_id": self.trailer.id,
            }
        )
        # pylint: disable=protected-access
        version_vals = document._build_version_vals(False)
        version = (
            self.env["deca.version"]
            .with_context(deca_version_commit=True)
            .create(version_vals)
        )
        original_vehicle_name = document.fleet_vehicle_name
        original_trailer_name = document.fleet_trailer_name

        self.vehicle.write({"license_plate": "UPDATED-001"})
        self.trailer.write({"license_plate": "UPDATED-002"})

        self.assertEqual(version.vehicle_plate, "DECA-001")
        self.assertEqual(version.trailer_plate, "TRAILER-002")
        self.assertEqual(version.fleet_vehicle_name, original_vehicle_name)
        self.assertEqual(version.fleet_trailer_name, original_trailer_name)

        with self.assertRaises(UserError):
            version.write({"fleet_vehicle_name": "CHANGED"})
