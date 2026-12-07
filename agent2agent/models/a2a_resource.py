# 2026 Moval Agroingeniería
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl.html)

import re

from odoo import _, api, fields, models
from odoo.exceptions import ValidationError

CODE_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,62}$")


class A2aResource(models.Model):
    """Approved public resource the reception agent may point to."""

    _name = "a2a.resource"
    _description = "A2A Public Resource"
    _order = "sequence, name"

    sequence = fields.Integer(default=10)
    active = fields.Boolean(default=True)
    name = fields.Char(required=True, translate=True)
    code = fields.Char(
        required=True,
        help="Stable identifier returned to remote agents (lowercase letters, "
        "digits, '-' and '_'). The resource with code 'contact' is offered when "
        "there is no answer or the request is out of scope.",
    )
    description = fields.Text(
        required=True,
        translate=True,
        help="What remote agents will find in this resource.",
    )
    url = fields.Char(string="URL", required=True)
    keywords = fields.Char(
        help="Comma-separated words or phrases (any language, accents ignored) "
        "that link a question to this resource. Only these terms are used: "
        "prefer specific phrases over generic words.",
    )
    audience = fields.Selection(
        [
            ("public", "Anyone"),
            ("customers", "Customers"),
            ("partners", "Partners"),
        ],
        required=True,
        default="public",
    )
    access_conditions = fields.Char(
        translate=True,
        help="E.g. 'Public' or 'Requires a customer account'.",
    )

    _sql_constraints = [
        ("code_uniq", "unique(code)", "The resource code must be unique."),
    ]

    @api.constrains("code")
    def _check_code(self):
        for resource in self:
            if not CODE_RE.match(resource.code or ""):
                raise ValidationError(
                    _(
                        "Invalid code %s: use lowercase letters, digits, '-' and '_'.",
                        resource.code,
                    ),
                )

    @api.constrains("url")
    def _check_url(self):
        for resource in self:
            if not (resource.url or "").startswith("https://"):
                raise ValidationError(
                    _("The URL of %s must start with https://.", resource.name),
                )
