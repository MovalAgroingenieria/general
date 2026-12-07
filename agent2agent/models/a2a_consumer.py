# 2026 Moval Agroingeniería
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl.html)

import hashlib
import hmac
import secrets

from odoo import _, api, fields, models

KEY_PREFIX = "a2a_"
# Characters of the key (after KEY_PREFIX) kept in clear to identify it in the UI.
KEY_HINT_LENGTH = 6


class A2aConsumer(models.Model):
    """External agent integration allowed to call the /a2a endpoint."""

    _name = "a2a.consumer"
    _description = "A2A Consumer"
    _rec_name = "partner_id"
    _order = "partner_id, id"

    partner_id = fields.Many2one(
        "res.partner",
        required=True,
        index=True,
        ondelete="restrict",
        help="Company or person that operates this external agent.",
    )
    active = fields.Boolean(default=True)
    notes = fields.Text(help="Who operates this integration and why it was granted.")
    key_hash = fields.Char(
        readonly=True,
        copy=False,
        index=True,
        groups="base.group_system",
    )
    key_hint = fields.Char(
        string="API Key",
        readonly=True,
        copy=False,
        help="First characters of the current API key. The full key is shown "
        "only once, when it is generated.",
    )
    key_date = fields.Datetime(string="Key Generated On", readonly=True, copy=False)
    last_request_date = fields.Datetime(readonly=True, copy=False)
    task_ids = fields.One2many("a2a.task", "consumer_id", string="Tasks")
    task_count = fields.Integer(compute="_compute_task_count")
    monthly_token_budget = fields.Integer(
        help="Maximum model tokens per calendar month for this consumer; "
        "afterwards only the rules answer. 0 = unlimited.",
    )
    month_tokens = fields.Integer(
        string="Tokens This Month",
        compute="_compute_month_tokens",
    )

    def _compute_month_tokens(self):
        for consumer in self:
            # pylint: disable=protected-access
            consumer.month_tokens = consumer._a2a_month_tokens()

    def _a2a_month_tokens(self):
        """Model tokens used by the consumer's tasks created this month."""
        self.ensure_one()
        if not self.id:
            return 0
        month_start = fields.Datetime.now().replace(
            day=1,
            hour=0,
            minute=0,
            second=0,
            microsecond=0,
        )
        groups = (
            self.env["a2a.task"]
            .sudo()
            .read_group(
                [("consumer_id", "=", self.id), ("create_date", ">=", month_start)],
                ["llm_tokens:sum"],
                [],
            )
        )
        return (groups[0]["llm_tokens"] or 0) if groups else 0

    def _compute_task_count(self):
        data = self.env["a2a.task"].read_group(
            [("consumer_id", "in", self.ids)],
            ["consumer_id"],
            ["consumer_id"],
        )
        counts = {d["consumer_id"][0]: d["consumer_id_count"] for d in data}
        for consumer in self:
            consumer.task_count = counts.get(consumer.id, 0)

    @api.model
    def _hash_key(self, key):
        secret = self.env["ir.config_parameter"].sudo().get_param("database.secret")
        return hmac.new(secret.encode(), key.encode(), hashlib.sha256).hexdigest()

    @api.model
    def _authenticate(self, key):
        """Return the active consumer owning ``key`` or an empty recordset."""
        if not isinstance(key, str) or not key.startswith(KEY_PREFIX):
            return self.browse()
        return self.sudo().search(
            [("key_hash", "=", self._hash_key(key)), ("active", "=", True)],
            limit=1,
        )

    def action_generate_key(self):
        """Create (or rotate) the API key and show it once in a wizard."""
        self.ensure_one()
        key = KEY_PREFIX + secrets.token_urlsafe(32)
        self.sudo().write(
            {
                "key_hash": self._hash_key(key),
                "key_hint": key[: len(KEY_PREFIX) + KEY_HINT_LENGTH] + "...",
                "key_date": fields.Datetime.now(),
            },
        )
        # The key travels only in this action; it is never stored in clear.
        return {
            "type": "ir.actions.act_window",
            "name": _("New API Key"),
            "res_model": "a2a.consumer.key.show",
            "view_mode": "form",
            "views": [(False, "form")],
            "target": "new",
            "context": {"default_consumer_id": self.id, "default_key": key},
        }

    def action_revoke_key(self):
        self.sudo().write({"key_hash": False, "key_hint": False, "key_date": False})

    def action_view_tasks(self):
        self.ensure_one()
        actions = self.env["ir.actions.actions"]
        action = actions._for_xml_id(  # pylint: disable=protected-access
            "agent2agent.a2a_task_action",
        )
        action["domain"] = [("consumer_id", "=", self.id)]
        return action
