# 2026 Moval Agroingeniería
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl.html)

from odoo import fields, models


class A2aConsumerKeyShow(models.AbstractModel):
    """Display a freshly generated API key once, without storing it."""

    _name = "a2a.consumer.key.show"
    _description = "Show A2A API Key"

    # Required by the onchange that fills the default values of the dialog.
    id = fields.Id()
    consumer_id = fields.Many2one("a2a.consumer", readonly=True)
    key = fields.Char(readonly=True)
