# Copyright 2026 Moval Agroingeniería
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl.html)
"""Agent Card of the reception agent, built from Odoo settings."""

from a2a.types.a2a_pb2 import (  # pylint: disable=no-name-in-module
    AgentCapabilities,
    AgentCard,
    AgentInterface,
    AgentProvider,
    AgentSkill,
    APIKeySecurityScheme,
    SecurityScheme,
)
from odoo.modules.module import get_manifest

API_KEY_HEADER = "X-API-Key"
SECURITY_SCHEME_NAME = "apiKey"
ENDPOINT_PATH = "/a2a"
# Defaults used when the settings are empty; {company} is the company name.
DEFAULT_AGENT_NAME = "{company} Reception Agent"
DEFAULT_AGENT_DESCRIPTION = (
    "Public reception agent of {company}: it points other agents to the official "
    "public resources and asks for clarification when a request is ambiguous. It "
    "only uses approved public information: it does not access customer data nor "
    "take commercial commitments. Access requires an API key issued by {company}, "
    "sent in the " + API_KEY_HEADER + " header."
)


def get_public_url(env):
    param = env["ir.config_parameter"].sudo()
    url = param.get_param("agent2agent.public_url") or param.get_param("web.base.url")
    return (url or "").rstrip("/")


def get_agent_company(env):
    """Company represented by the agent (as superuser), in the env language."""
    # pylint: disable=protected-access
    return env["res.company"]._a2a_agent_company()


def get_agent_identity(env):
    """(name, description) published in the card: settings or defaults.

    The description is translated in the language of ``env`` (the one
    requested with Accept-Language for public requests).
    """
    param = env["ir.config_parameter"].sudo()
    agent_company = get_agent_company(env)
    company = agent_company.name or "Odoo"
    name = param.get_param("agent2agent.agent_name") or DEFAULT_AGENT_NAME
    description = (
        agent_company.a2a_agent_description or ""
    ).strip() or DEFAULT_AGENT_DESCRIPTION
    return name.replace("{company}", company), description.replace("{company}", company)


def build_agent_card(env):
    base_url = get_public_url(env)
    endpoint = base_url + ENDPOINT_PATH
    company = get_agent_company(env)
    name, description = get_agent_identity(env)
    card = AgentCard(
        name=name,
        description=description,
        version=get_manifest("agent2agent")["version"],
        provider=AgentProvider(
            organization=company.name or name,
            url=company.website or base_url,
        ),
        icon_url=base_url + "/agent2agent/static/description/icon.png",
        supported_interfaces=[
            AgentInterface(
                url=endpoint,
                protocol_binding="JSONRPC",
                protocol_version="1.0",
            ),
            # Same endpoint for v0.3 clients; the SDK adds the legacy card fields.
            AgentInterface(
                url=endpoint,
                protocol_binding="JSONRPC",
                protocol_version="0.3",
            ),
        ],
        capabilities=AgentCapabilities(streaming=False, push_notifications=False),
        default_input_modes=["text/plain", "application/json"],
        default_output_modes=["text/plain", "application/json"],
        security_schemes={
            SECURITY_SCHEME_NAME: SecurityScheme(
                api_key_security_scheme=APIKeySecurityScheme(
                    location="header",
                    name=API_KEY_HEADER,
                    description="API key issued to each registered agent.",
                ),
            ),
        },
        skills=[
            AgentSkill(
                id="public-information",
                name="Public information",
                description=(
                    "Answers where to find official public resources (website, "
                    "products and services, documentation, contact, customer "
                    "access...). "
                    "Replies with a short text and a structured data part with "
                    "the result, the matching official resources and suggested "
                    "next steps. It may ask for clarification (input-required) "
                    "and states when it has no answer."
                ),
                tags=["resources", "documentation", "support", "contact"],
                examples=[
                    "Where can I find your product documentation?",
                    "How can I contact your team to request a quote?",
                    "¿Dónde está el acceso para clientes?",
                ],
                input_modes=["text/plain", "application/json"],
                output_modes=["text/plain", "application/json"],
            ),
        ],
    )
    card.security_requirements.add().schemes[SECURITY_SCHEME_NAME].SetInParent()
    return card
