# 2026 Moval Agroingeniería
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl-3.0).
# pylint: disable=invalid-name,protected-access

from datetime import timedelta
from unittest.mock import patch

from odoo import fields
from odoo.tests import tagged
from odoo.tools import format_date

from .common import TimesheetComplianceCase


@tagged("post_install", "-at_install")
class TestUxActionContexts(TimesheetComplianceCase):
    def test_moval_action_merge_context_dict(self):
        """Merging into dict context leaves previous keys and adds new ones."""
        m = self.env["timesheet.compliance"]
        base = {"id": 1, "name": "x", "context": {"a": 1, "b": 2}}
        m._moval_action_merge_context(base, b=3, c=4)
        self.assertEqual(
            base["context"],
            {"a": 1, "b": 3, "c": 4},
        )

    def test_moval_action_merge_context_string(self):
        """Merging into string context (literal) produces updated dict on action."""
        m = self.env["timesheet.compliance"]
        base = {"id": 1, "name": "x", "context": "{'foo': 1}"}
        m._moval_action_merge_context(base, search_default_x=1)
        self.assertEqual(base["context"], {"foo": 1, "search_default_x": 1})

    def test_action_open_compliance_today_domain_and_name(self):
        today = fields.Date.context_today(self.env.user)
        m = self.env["timesheet.compliance"]
        act = m.action_open_compliance_today()
        self.assertIn("name", act)
        self.assertEqual(
            act["name"],
            "Timesheet compliance: today",
        )
        self.assertEqual(act["domain"], [("date", "=", today)])
        self.assertIsInstance(act.get("context"), dict)

    def test_action_open_daily_compliance_yesterday_today(self):
        today = fields.Date.context_today(self.env.user)
        yesterday = today - timedelta(days=1)
        act = self.env["timesheet.compliance"].action_open_daily_compliance()
        self.assertEqual(
            act["name"],
            "Timesheet compliance: last 2 days",
        )
        self.assertIn(("date", ">=", yesterday), act["domain"])
        self.assertIn(("date", "<=", today), act["domain"])

    def test_action_open_analysis_today_merges_pivot_context(self):
        m = self.env["timesheet.compliance"]
        act = m.action_open_analysis_today()
        today = fields.Date.context_today(m.env.user)
        self.assertEqual(act.get("res_model"), "timesheet.compliance")
        self.assertIn("pivot", act.get("view_mode", ""))
        self.assertEqual(act.get("domain"), [("date", "=", today)])
        ctx = act.get("context") or {}
        self.assertEqual(ctx.get("search_default_groupby_dept"), 1)
        self.assertEqual(ctx.get("search_default_groupby_date"), 1)

    def test_period_analysis_actions_do_not_add_month_filter(self):
        """The period domain must not be combined with the base 'current month'
        default filter (it hid the previous month days of a week or yesterday)."""
        m = self.env["timesheet.compliance"]
        base = self.env.ref(
            "moval_timesheet_compliance.action_moval_timesheet_compliance_pivot"
        )
        self.assertIn("search_default_compliance_date", base.context)
        first_of_month = fields.Date.to_date("2026-12-01")
        with patch(
            "odoo.fields.Date.context_today", return_value=first_of_month
        ):
            actions = {
                "today": m.action_open_analysis_today(),
                "yesterday": m.action_open_analysis_yesterday(),
                "this_week": m.action_open_analysis_this_week(),
                "this_month": m.action_open_analysis_this_month(),
            }
        for name, act in actions.items():
            self.assertNotIn(
                "search_default_compliance_date", act["context"], name
            )
        self.assertEqual(
            actions["yesterday"]["domain"],
            [("date", "=", fields.Date.to_date("2026-11-30"))],
        )
        self.assertIn(
            ("date", ">=", fields.Date.to_date("2026-11-30")),
            actions["this_week"]["domain"],
        )

    def _compliance_record(self, **vals):
        employee = self.env["hr.employee"].create({"name": "Employee UX"})
        values = {
            "employee_id": employee.id,
            "date": fields.Date.to_date("2026-12-01"),
            "state": "ok",
        }
        values.update(vals)
        return self.env["timesheet.compliance"].create(values)

    def test_record_display_name(self):
        rec = self._compliance_record()
        self.assertEqual(
            rec.display_name,
            "Employee UX - %s" % format_date(self.env, rec.date),
        )

    def test_button_action_titles_are_translated(self):
        if not self.env["res.lang"]._lang_get("es_ES"):
            self.skipTest("es_ES not installed")
        rec = self._compliance_record().with_context(lang="es_ES")
        self.assertIn("Employee UX", rec.action_open_timesheets()["name"])
        self.assertTrue(
            rec.action_open_timesheets()["name"].startswith("Líneas de parte")
        )
        self.assertTrue(
            rec.action_open_attendances()["name"].startswith("Asistencias")
        )

    def test_b2_rows_telework_label_is_translated(self):
        if not self.env["res.lang"]._lang_get("es_ES"):
            self.skipTest("es_ES not installed")
        rec = self._compliance_record(telework=True)
        rows = rec.with_context(lang="es_ES")._get_b2_rows()
        self.assertEqual(rows[0]["telework"], "Sí")

    def test_generic_pct_is_averaged_when_grouped(self):
        employee = self.env["hr.employee"].create({"name": "Employee Avg"})
        recs = self.env["timesheet.compliance"]
        for day, pct in (("2026-12-01", 0.2), ("2026-12-02", 0.6)):
            recs |= recs.create(
                {
                    "employee_id": employee.id,
                    "date": fields.Date.to_date(day),
                    "generic_pct": pct,
                }
            )
        group = recs.read_group(
            [("id", "in", recs.ids)], ["generic_pct"], ["employee_id"]
        )[0]
        self.assertAlmostEqual(group["generic_pct"], 0.4)

    def test_compliance_pivot_url_uses_employee_groupby(self):
        """E-mail / weekly pivot deep link keeps group-by keys matching search filters."""
        m = self.env["timesheet.compliance"]
        dept = self.env["hr.department"].search([], limit=1)
        if not dept:
            self.skipTest("No department in DB for pivot URL test")
        d0 = fields.Date.context_today(m.env.user)
        d1 = d0
        url = m._get_compliance_pivot_url(dept, d0, d1)
        if not url:
            self.skipTest("No base URL configured")
        self.assertIn("search_default_groupby_emp", url)
        self.assertIn("search_default_groupby_date", url)
