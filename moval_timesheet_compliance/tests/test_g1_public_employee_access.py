# 2026 Moval Agroingeniería
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).

from datetime import datetime

from odoo.tests import new_test_user, tagged
from odoo.tests.common import TransactionCase


@tagged("post_install", "-at_install")
class TestPublicEmployeeAccess(TransactionCase):
    """Users without HR rights read hr.employee through hr.employee.public."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.user = new_test_user(
            cls.env, login="tsc_public_access_user", groups="base.group_user"
        )
        cls.employee = cls.env["hr.employee"].create(
            {"name": "Own Employee", "user_id": cls.user.id}
        )
        cls.excluded = cls.env["hr.employee"].create(
            {"name": "Excluded Colleague", "x_timesheet_compliance_excluded": True}
        )

    def test_non_hr_user_reads_employees(self):
        employees = (self.employee | self.excluded).with_user(self.user)
        self.assertEqual(
            sorted(employees.mapped("name")), ["Excluded Colleague", "Own Employee"]
        )
        self.assertTrue(employees.filtered("x_timesheet_compliance_excluded"))

    def test_non_hr_user_searches_by_exclusion_flag(self):
        found = (
            self.env["hr.employee"]
            .with_user(self.user)
            .search(
                [
                    ("x_timesheet_compliance_excluded", "=", True),
                    ("id", "in", (self.employee | self.excluded).ids),
                ]
            )
        )
        self.assertEqual(found, self.excluded)

    def test_attendance_hook_as_non_hr_user(self):
        attendance = (
            self.env["hr.attendance"]
            .with_context(skip_timesheet_compliance_recompute=True)
            .create(
                {
                    "employee_id": self.employee.id,
                    "check_in": datetime(2026, 3, 2, 8, 0),
                    "check_out": datetime(2026, 3, 2, 14, 0),
                }
            )
        )
        self.env.invalidate_all()
        hook_attendance = attendance.with_user(self.user)
        # pylint: disable-next=protected-access
        pairs = hook_attendance._compliance_employee_id_date_tuples()
        self.assertEqual({emp_id for emp_id, _day in pairs}, {self.employee.id})
