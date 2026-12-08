# 2026 Moval Agroingeniería
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl.html)

from odoo import api, fields, models

AGENT_COMPANY_PARAM = "agent2agent.company_id"


class ResCompany(models.Model):
    _inherit = "res.company"

    a2a_agent_description = fields.Text(
        string="Agent Description",
        translate=True,
        help="Description published in the Agent Card, in the language requested "
        "by the remote agent; {company} is replaced by the company name. Empty: "
        "a generic description of a reception agent.",
    )
    a2a_agent_instructions = fields.Text(
        string="Agent Knowledge",
        help="Public facts the triage model may use to answer directly (schedules, "
        "services, policies...). {company} is replaced by the company name. "
        "Never put confidential information here.",
    )

    @api.model
    def _a2a_agent_company(self):
        """Company represented by the reception agent, as superuser.

        One agent per database: the company set in the settings, else the
        company of the public user (the one of anonymous requests).
        """
        companies = self.sudo().with_context(active_test=False)
        param = self.env["ir.config_parameter"].sudo().get_param(AGENT_COMPANY_PARAM)
        try:
            company = companies.browse(int(param or 0)).exists()
        except ValueError:
            company = companies.browse()
        if not company:
            public_user = self.env.ref("base.public_user", raise_if_not_found=False)
            company = public_user.sudo().company_id if public_user else None
        return company or self.env.company.sudo()
