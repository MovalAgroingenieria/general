# 2026 Moval Agroingeniería
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl.html)

from odoo import fields, models


class A2aTaskMessage(models.Model):
    """Readable copy of a message or artifact of an A2A task."""

    _name = "a2a.task.message"
    _description = "A2A Task Message"
    _order = "task_id, sequence, id"

    task_id = fields.Many2one(
        "a2a.task",
        required=True,
        readonly=True,
        index=True,
        ondelete="cascade",
    )
    consumer_id = fields.Many2one(related="task_id.consumer_id", store=True)
    sequence = fields.Integer(readonly=True)
    reference = fields.Char(
        readonly=True,
        help="A2A messageId, or artifactId for artifacts.",
    )
    role = fields.Selection(
        [("user", "Remote Agent"), ("agent", "Local Agent"), ("artifact", "Artifact")],
        required=True,
        readonly=True,
    )
    text = fields.Text(readonly=True)
    data_json = fields.Text(string="Structured Data", readonly=True)
    other_parts = fields.Integer(
        readonly=True,
        help="Number of file or binary parts (not stored).",
    )
