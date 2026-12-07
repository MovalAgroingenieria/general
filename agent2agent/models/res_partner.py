# 2026 Moval Agroingeniería
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl.html)

from odoo import fields, models


class ResPartner(models.Model):
    _inherit = "res.partner"

    a2a_consumer_ids = fields.One2many(
        "a2a.consumer",
        "partner_id",
        string="A2A Consumers",
        groups="agent2agent.group_a2a_user",
    )
    a2a_consumer_count = fields.Integer(
        compute="_compute_a2a_consumer_count",
        groups="agent2agent.group_a2a_user",
    )

    def _compute_a2a_consumer_count(self):
        data = self.env["a2a.consumer"].read_group(
            [("partner_id", "in", self.ids)],
            ["partner_id"],
            ["partner_id"],
        )
        counts = {d["partner_id"][0]: d["partner_id_count"] for d in data}
        for partner in self:
            partner.a2a_consumer_count = counts.get(partner.id, 0)

    def action_view_a2a_consumers(self):
        self.ensure_one()
        actions = self.env["ir.actions.actions"]
        action = actions._for_xml_id(  # pylint: disable=protected-access
            "agent2agent.a2a_consumer_action",
        )
        action["domain"] = [("partner_id", "=", self.id)]
        action["context"] = {"default_partner_id": self.id}
        return action
