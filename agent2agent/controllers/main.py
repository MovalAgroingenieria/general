# Copyright 2026 Moval Agroingeniería
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl.html)

import json
import logging
from datetime import timedelta

import psycopg2
from a2a.server.request_handlers.response_helpers import agent_card_to_dict
from odoo import fields, http
from odoo.http import Response, request

from ..a2a_server.card import API_KEY_HEADER, ENDPOINT_PATH, build_agent_card
from ..a2a_server.service import handle_jsonrpc

_logger = logging.getLogger(__name__)

AGENT_CARD_PATH = "/.well-known/agent-card.json"
JSON_CONTENT_TYPES = ("application/json", "application/a2a+json")
DEFAULT_MAX_BODY_BYTES = 64 * 1024
# JSON-RPC 2.0 error codes; -32000 is in the range reserved for servers.
INVALID_REQUEST = -32600
INTERNAL_ERROR = -32603
UNAUTHORIZED = -32000
LAST_REQUEST_PRECISION = timedelta(minutes=1)


def _jsonrpc_error(code, message, status=200, request_id=None):
    body = {
        "jsonrpc": "2.0",
        "id": request_id,
        "error": {"code": code, "message": message},
    }
    return Response(json.dumps(body), status=status, content_type="application/json")


def _request_id(body):
    try:
        value = json.loads(body).get("id")
    except (ValueError, AttributeError):
        return None
    if isinstance(value, bool) or not isinstance(value, (str, int)):
        return None
    return value


class A2aController(http.Controller):
    @http.route(
        AGENT_CARD_PATH,
        type="http",
        auth="public",
        methods=["GET"],
        cors="*",
        csrf=False,
        save_session=False,
    )
    def agent_card(self):
        card = agent_card_to_dict(
            build_agent_card(request.env(context=self._card_context())),
        )
        return Response(
            json.dumps(card),
            content_type="application/json",
            # The description is translated according to Accept-Language.
            headers=[
                ("Cache-Control", "public, max-age=300"),
                ("Vary", "Accept-Language"),
            ],
        )

    @staticmethod
    def _card_context():
        """Language of the card: the one requested if installed, else English.

        Odoo would fall back to the company language, but remote agents rarely
        send Accept-Language and the source of the texts is English.
        """
        lang = request.best_lang
        installed = {code for code, _name in request.env["res.lang"].get_installed()}
        return dict(request.env.context, lang=lang if lang in installed else "en_US")

    @http.route(
        ENDPOINT_PATH,
        type="http",
        auth="public",
        methods=["POST"],
        csrf=False,
        save_session=False,
    )
    def a2a_endpoint(self):
        httprequest = request.httprequest
        if (httprequest.mimetype or "").lower() not in JSON_CONTENT_TYPES:
            return _jsonrpc_error(
                INVALID_REQUEST,
                "Content-Type must be application/json (JSON-RPC 2.0).",
                status=415,
            )
        body = self._read_body(httprequest, self._max_body_bytes())
        if body is None:
            return _jsonrpc_error(
                INVALID_REQUEST,
                "Request body too large.",
                status=413,
            )
        # pylint: disable=protected-access
        consumer = request.env["a2a.consumer"]._authenticate(
            httprequest.headers.get(API_KEY_HEADER),
        )
        if not consumer:
            _logger.info("A2A authentication failed from %s", httprequest.remote_addr)
            return _jsonrpc_error(
                UNAUTHORIZED,
                f"Unauthorized: send a valid API key in the {API_KEY_HEADER} header.",
                status=401,
                request_id=_request_id(body),
            )
        self._touch_consumer(consumer)
        status, headers, response_body = handle_jsonrpc(
            request.env,
            consumer,
            body,
            httprequest.headers.items(),
        )
        response_body = self._hide_internal_errors(consumer, response_body)
        return Response(response_body, status=status, headers=headers)

    def _max_body_bytes(self):
        param = request.env["ir.config_parameter"].sudo()
        try:
            return int(param.get_param("agent2agent.max_body_bytes") or 0) or (
                DEFAULT_MAX_BODY_BYTES
            )
        except ValueError:
            return DEFAULT_MAX_BODY_BYTES

    def _read_body(self, httprequest, max_bytes):
        """Raw body, or None when it exceeds ``max_bytes``.

        Werkzeug reads at most Content-Length bytes, checked beforehand.
        """
        if (httprequest.content_length or 0) > max_bytes:
            return None
        body = httprequest.get_data(cache=False)
        return None if len(body) > max_bytes else body

    def _touch_consumer(self, consumer):
        # Throttled to avoid one write (and lock) on the consumer per request.
        now = fields.Datetime.now()
        last = consumer.last_request_date
        if not last or now - last >= LAST_REQUEST_PRECISION:
            consumer.sudo().write({"last_request_date": now})

    def _hide_internal_errors(self, consumer, response_body):
        """Never expose internal error details to remote agents."""
        try:
            payload = json.loads(response_body)
        except ValueError:
            return response_body
        error = payload.get("error") if isinstance(payload, dict) else None
        if not isinstance(error, dict) or error.get("code") != INTERNAL_ERROR:
            return response_body
        _logger.error(
            "A2A internal error for consumer %s: %s",
            consumer.id,
            error.get("message"),
        )
        self._rollback_if_aborted()
        payload["error"] = {"code": INTERNAL_ERROR, "message": "Internal error"}
        return json.dumps(payload).encode()

    def _rollback_if_aborted(self):
        """Discard the transaction only when a database error broke it."""
        cr = request.env.cr
        try:
            with cr.savepoint(flush=False):
                cr.execute("SELECT 1")
        except psycopg2.Error:
            cr.rollback()
