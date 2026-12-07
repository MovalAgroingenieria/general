# 2026 Moval Agroingeniería
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl.html)

import json

from odoo import _, api, fields, models
from odoo.exceptions import ValidationError

DESCRIPTION_PARAM = "agent2agent.agent_description"
INSTRUCTIONS_PARAM = "agent2agent.agent_instructions"


class ResConfigSettings(models.TransientModel):
    _inherit = "res.config.settings"

    a2a_retention_days = fields.Integer(
        string="A2A Task Retention (days)",
        config_parameter="agent2agent.retention_days",
        default=0,
        help="Tasks without activity for longer are deleted daily. "
        "0 keeps them forever.",
    )
    a2a_agent_name = fields.Char(
        string="Agent Name",
        config_parameter="agent2agent.agent_name",
        help="Name published in the Agent Card; {company} is replaced by the "
        "company name. Empty: '{company} Reception Agent'.",
    )
    # Text fields cannot use config_parameter: stored by get/set_values.
    a2a_agent_description = fields.Text(
        string="Agent Description",
        help="Description published in the Agent Card; {company} is replaced by "
        "the company name. Empty: a generic description of a reception agent.",
    )
    a2a_public_url = fields.Char(
        string="A2A Public URL",
        config_parameter="agent2agent.public_url",
        help="Public base URL announced to remote agents, e.g. "
        "https://agents.example.com. Empty: the web.base.url parameter.",
    )

    a2a_llm_base_url = fields.Char(
        string="Triage Model URL",
        config_parameter="agent2agent.llm_base_url",
        help="Base URL of an OpenAI-compatible API, e.g. https://api.openai.com/v1 "
        "or http://ollama-host:11434. Empty: no model, only the catalog rules.",
    )
    a2a_llm_model = fields.Char(
        string="Triage Model",
        config_parameter="agent2agent.llm_model",
        help="Model name, e.g. gpt-4.1-mini or qwen3:latest.",
    )
    a2a_llm_api_key = fields.Char(
        string="Triage Model API Key",
        config_parameter="agent2agent.llm_api_key",
        help="Sent as a Bearer token. Empty for servers without authentication.",
    )
    a2a_llm_timeout = fields.Integer(
        string="Triage Model Timeout (s)",
        config_parameter="agent2agent.llm_timeout",
        default=30,
    )
    a2a_llm_extra_params = fields.Char(
        string="Triage Model Extra Parameters",
        config_parameter="agent2agent.llm_extra_params",
        help='JSON object merged into each request, e.g. {"reasoning_effort": '
        '"none"} or {"temperature": 0}.',
    )
    a2a_agent_instructions = fields.Text(
        string="Agent Knowledge",
        help="Public facts the triage model may use to answer directly (schedules, "
        "services, policies...). {company} is replaced by the company name. "
        "Never put confidential information here.",
    )

    a2a_oracle_provider = fields.Selection(
        [("manual", "Manual"), ("chatgpt_workspace", "ChatGPT Workspace")],
        string="Escalation Oracle",
        default="manual",
        config_parameter="agent2agent.oracle_provider",
    )
    a2a_oracle_channel_id = fields.Char(
        string="Workspace Agent API Channel",
        config_parameter="agent2agent.oracle_channel_id",
    )
    a2a_oracle_access_token = fields.Char(
        string="Workspace Agents Access Token",
        groups="base.group_system",
        config_parameter="agent2agent.oracle_access_token",
    )
    a2a_oracle_reply_email = fields.Char(
        string="Oracle Reply Address",
        config_parameter="agent2agent.oracle_reply_email",
        help="Deliver this address to the a2a-oracle alias in this database.",
    )
    a2a_oracle_sender = fields.Char(
        string="Oracle Sender",
        config_parameter="agent2agent.oracle_sender",
        help="Exact From address used by the agent's connected email account.",
    )

    @api.constrains(
        "a2a_oracle_provider", "a2a_oracle_channel_id",
        "a2a_oracle_access_token", "a2a_oracle_reply_email", "a2a_oracle_sender",
    )
    def _check_a2a_oracle(self):
        for settings in self:
            if settings.a2a_oracle_provider == "chatgpt_workspace":
                config = {
                    key: (settings["a2a_oracle_" + key] or "").strip()
                    for key in (
                        "provider", "channel_id", "access_token",
                        "reply_email", "sender",
                    )
                }
                # pylint: disable=protected-access
                self.env["a2a.oracle"]._validate_configuration(config)

    @api.constrains("a2a_llm_extra_params")
    def _check_a2a_llm_extra_params(self):
        for settings in self.filtered("a2a_llm_extra_params"):
            try:
                value = json.loads(settings.a2a_llm_extra_params)
            except ValueError as error:
                raise ValidationError(
                    _("The extra parameters of the triage model must be JSON."),
                ) from error
            if not isinstance(value, dict):
                raise ValidationError(
                    _("The extra parameters of the triage model must be an object."),
                )

    @api.model
    def get_values(self):
        res = super().get_values()
        param = self.env["ir.config_parameter"].sudo()
        res.update(
            a2a_agent_description=param.get_param(DESCRIPTION_PARAM),
            a2a_agent_instructions=param.get_param(INSTRUCTIONS_PARAM),
        )
        return res

    def set_values(self):
        res = super().set_values()
        param = self.env["ir.config_parameter"].sudo()
        param.set_param(
            DESCRIPTION_PARAM,
            (self.a2a_agent_description or "").strip() or False,
        )
        param.set_param(
            INSTRUCTIONS_PARAM,
            (self.a2a_agent_instructions or "").strip() or False,
        )
        return res
