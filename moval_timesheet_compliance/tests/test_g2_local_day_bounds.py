# 2026 Moval Agroingeniería
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
# pylint: disable=protected-access

from datetime import date, datetime

from odoo.tests import tagged
from odoo.tests.common import TransactionCase


@tagged("post_install", "-at_install")
class TestLocalDayBounds(TransactionCase):
    """Attendances (UTC datetimes) are bucketed by the employee's local day."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.compliance = cls.env["timesheet.compliance"]
        cls.employee = cls.env["hr.employee"].create(
            {"name": "Employee Local Day", "tz": "Europe/Madrid"}
        )

    def _bounds(self, day):
        return self.compliance._compliance_day_bounds_utc(
            date.fromisoformat(day), self.employee
        )

    def test_day_bounds_winter_summer_and_dst_changes(self):
        cases = {
            # winter, UTC+1
            "2026-12-01": (datetime(2026, 11, 30, 23), datetime(2026, 12, 1, 23)),
            # summer, UTC+2
            "2026-10-10": (datetime(2026, 10, 9, 22), datetime(2026, 10, 10, 22)),
            # spring forward: 23 hour day
            "2026-03-29": (datetime(2026, 3, 28, 23), datetime(2026, 3, 29, 22)),
            # fall back: 25 hour day
            "2026-10-25": (datetime(2026, 10, 24, 22), datetime(2026, 10, 25, 23)),
        }
        for day, expected in cases.items():
            self.assertEqual(self._bounds(day), expected, day)

    def test_utc_fallback_without_timezone(self):
        self.env.user.tz = False
        employee = self.env["hr.employee"].new(
            {
                "name": "No tz",
                "tz": False,
                "resource_calendar_id": False,
                "company_id": False,
            }
        )
        self.assertEqual(
            self.compliance._compliance_day_bounds_utc(date(2026, 12, 1), employee),
            (datetime(2026, 12, 1), datetime(2026, 12, 2)),
        )

    def test_after_midnight_check_in_counts_for_local_day(self):
        """Real case: check-in at 00:26 Madrid time is 22:26 UTC of the day before."""
        attendance = (
            self.env["hr.attendance"]
            .with_context(skip_timesheet_compliance_recompute=True)
            .create(
                {
                    "employee_id": self.employee.id,
                    "check_in": datetime(2026, 10, 9, 22, 26),
                    "check_out": datetime(2026, 10, 10, 0, 50),
                }
            )
        )
        self.assertEqual(
            self.compliance._compliance_date_for_attendance_checkin(
                attendance.check_in, self.employee
            ),
            date(2026, 10, 10),
        )
        self.assertAlmostEqual(
            self.compliance._get_attendance_hours(self.employee, date(2026, 10, 10)),
            attendance.worked_hours,
        )
        self.assertEqual(
            self.compliance._get_attendance_hours(self.employee, date(2026, 10, 9)),
            0.0,
        )
        record = self.compliance.create(
            {"employee_id": self.employee.id, "date": date(2026, 10, 10)}
        )
        domain = record.action_open_attendances()["domain"]
        self.assertIn(("check_in", ">=", datetime(2026, 10, 9, 22)), domain)
        self.assertIn(("check_in", "<", datetime(2026, 10, 10, 22)), domain)
        self.assertEqual(self.env["hr.attendance"].search(domain), attendance)
