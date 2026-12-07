# 2026 Moval Agroingeniería
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl.html)

import json
import logging
import re
import time

import httpx
from odoo import api, models

_logger = logging.getLogger(__name__)

DEFAULT_TIMEOUT = 30
THINK_RE = re.compile(r"<think>.*?</think>", re.DOTALL)
FENCE_RE = re.compile(r"^```(?:json)?\s*|\s*```$")


class LlmError(Exception):
    """The language model could not give a usable answer."""


class A2aLlm(models.AbstractModel):
    """Client of an OpenAI-compatible Chat Completions API.

    Works with OpenAI, Ollama (``/v1``), vLLM, LiteLLM and similar servers.
    Only structured (JSON schema) answers are requested.
    """

    _name = "a2a.llm"
    _description = "A2A Language Model Client"

    @api.model
    def _a2a_config(self):
        param = self.env["ir.config_parameter"].sudo()
        try:
            timeout = float(param.get_param("agent2agent.llm_timeout") or 0)
        except ValueError:
            timeout = 0
        try:
            extra = json.loads(param.get_param("agent2agent.llm_extra_params") or "{}")
        except ValueError:
            _logger.warning("Invalid agent2agent.llm_extra_params; ignored.")
            extra = {}
        return {
            "base_url": (param.get_param("agent2agent.llm_base_url") or "").strip(),
            "model": (param.get_param("agent2agent.llm_model") or "").strip(),
            "api_key": (param.get_param("agent2agent.llm_api_key") or "").strip(),
            "timeout": timeout if timeout > 0 else DEFAULT_TIMEOUT,
            "extra": extra if isinstance(extra, dict) else {},
        }

    @api.model
    def _a2a_enabled(self):
        config = self._a2a_config()
        return bool(config["base_url"] and config["model"])

    @api.model
    def _a2a_endpoint(self, base_url):
        base_url = base_url.rstrip("/")
        if not base_url.endswith("/v1"):
            base_url += "/v1"
        return base_url + "/chat/completions"

    @api.model
    def _a2a_parse(self, content):
        content = FENCE_RE.sub("", THINK_RE.sub("", content or "").strip())
        try:
            value = json.loads(content)
        except ValueError as error:
            raise LlmError("answer is not JSON") from error
        if not isinstance(value, dict):
            raise LlmError("answer is not a JSON object")
        return value

    @api.model
    def _a2a_chat(self, messages, schema_name, schema):
        """Send ``messages``; return (JSON object answered, usage dict).

        :raise LlmError: not configured, network/HTTP error or invalid answer.
        """
        config = self._a2a_config()
        if not (config["base_url"] and config["model"]):
            raise LlmError("not configured")
        payload = {
            "model": config["model"],
            "messages": messages,
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": schema_name, "strict": True, "schema": schema},
            },
        }
        payload.update(config["extra"])
        headers = {}
        if config["api_key"]:
            headers["Authorization"] = f"Bearer {config['api_key']}"
        start = time.monotonic()
        try:
            with httpx.Client(timeout=config["timeout"]) as client:
                response = client.post(
                    self._a2a_endpoint(config["base_url"]),
                    json=payload,
                    headers=headers,
                )
            response.raise_for_status()
            body = response.json()
            content = body["choices"][0]["message"]["content"]
        except httpx.TimeoutException as error:
            raise LlmError("timeout") from error
        except httpx.HTTPStatusError as error:
            _logger.warning(
                "Triage model HTTP %s: %s",
                error.response.status_code,
                error.response.text[:500],
            )
            raise LlmError(f"HTTP {error.response.status_code}") from error
        except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError) as error:
            _logger.warning("Triage model call failed: %s", error)
            raise LlmError(type(error).__name__) from error
        usage = body.get("usage") or {}
        return self._a2a_parse(content), {
            "model": body.get("model") or config["model"],
            "tokens": int(usage.get("total_tokens") or 0),
            "latency_ms": int((time.monotonic() - start) * 1000),
        }
