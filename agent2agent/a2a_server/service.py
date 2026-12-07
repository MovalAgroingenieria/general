# Copyright 2026 Moval Agroingeniería
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl.html)
"""Run one A2A JSON-RPC call with the SDK, synchronously, inside Odoo.

The SDK is asynchronous and expects Starlette requests. Each call gets its own
event loop, request handler and dispatcher: nothing asynchronous is shared
between requests, and every coroutine runs in the thread (and on the cursor)
of the current Odoo request.
"""

import asyncio
import json

from a2a.auth.user import User
from a2a.server.agent_execution import SimpleRequestContextBuilder
from a2a.server.request_handlers import DefaultRequestHandler
from a2a.server.routes import DefaultServerCallContextBuilder
from a2a.server.routes.jsonrpc_dispatcher import JsonRpcDispatcher
from starlette.requests import Request

from .card import API_KEY_HEADER, ENDPOINT_PATH, build_agent_card
from .executor import OdooAgentExecutor
from .task_store import CONSUMER_STATE_KEY, OdooTaskStore

# After the response is built, SDK tasks still finishing get IDLE_WINDOW
# seconds to make progress each round, up to SETTLE_TIMEOUT seconds in total.
IDLE_WINDOW = 0.05
SETTLE_TIMEOUT = 5
STREAMING_METHODS = {
    "SendStreamingMessage",
    "SubscribeToTask",
    "message/stream",
    "tasks/resubscribe",
}
# A2A UnsupportedOperationError (same code in v1.0 and v0.3).
UNSUPPORTED_OPERATION = -32004


class ConsumerUser(User):
    def __init__(self, consumer):
        self._name = f"a2a.consumer:{consumer.id}"

    @property
    def is_authenticated(self):
        return True

    @property
    def user_name(self):
        return self._name


class ConsumerContextBuilder(DefaultServerCallContextBuilder):
    """Bind the call to the authenticated consumer; drop the API key header."""

    def __init__(self, consumer):
        self.consumer = consumer

    def build(self, request):
        context = super().build(request)
        context.user = ConsumerUser(self.consumer)
        context.state[CONSUMER_STATE_KEY] = self.consumer.id
        context.state["headers"] = {
            key: value
            for key, value in context.state.get("headers", {}).items()
            if key.lower() != API_KEY_HEADER.lower()
        }
        return context


class StoredContextBuilder(SimpleRequestContextBuilder):
    """A message may name its task without the contextId (optional in the
    protocol): use the stored one instead of letting the SDK generate a new
    context, which it would then reject as a mismatch."""

    def __init__(self, task_store):
        super().__init__(should_populate_referred_tasks=False, task_store=None)
        self._tasks = task_store

    async def build(  # pylint: disable=too-many-arguments,too-many-positional-arguments
        self,
        context,
        params=None,
        task_id=None,
        context_id=None,
        task=None,
    ):
        if task_id and not context_id:
            stored = await self._tasks.get(task_id, context)
            if stored is not None:
                context_id = stored.context_id or None
        return await super().build(
            context,
            params=params,
            task_id=task_id,
            context_id=context_id,
            task=task,
        )


def _starlette_request(body, headers):
    scope = {
        "type": "http",
        "http_version": "1.1",
        "method": "POST",
        "scheme": "http",
        "path": ENDPOINT_PATH,
        "raw_path": ENDPOINT_PATH.encode(),
        "query_string": b"",
        "root_path": "",
        "headers": [
            (key.lower().encode("latin-1"), value.encode("latin-1"))
            for key, value in headers
        ],
        "client": None,
        "server": None,
    }
    sent = False

    async def receive():
        nonlocal sent
        if sent:
            return {"type": "http.disconnect"}
        sent = True
        return {"type": "http.request", "body": body, "more_body": False}

    return Request(scope, receive)


async def _settle_background_tasks():
    """Let finishing SDK tasks end; stop as soon as the loop is idle.

    Tasks still pending after an idle window are parked waiting for further
    requests (e.g. an interrupted task waiting for input) and are closed by
    ``aclose``. The agent itself never runs in the background: responders are
    synchronous, so every event of a turn is queued before the response.
    """
    loop = asyncio.get_running_loop()
    deadline = loop.time() + SETTLE_TIMEOUT
    while loop.time() < deadline:
        pending = [
            task
            for task in asyncio.all_tasks()
            if task is not asyncio.current_task() and not task.done()
        ]
        if not pending:
            return
        done, _pending = await asyncio.wait(pending, timeout=IDLE_WINDOW)
        if not done:
            return


async def _dispatch(env, consumer, body, headers):
    task_store = OdooTaskStore(env)
    handler = DefaultRequestHandler(
        agent_executor=OdooAgentExecutor(env),
        task_store=task_store,
        agent_card=build_agent_card(env),
        request_context_builder=StoredContextBuilder(task_store),
    )
    dispatcher = JsonRpcDispatcher(
        request_handler=handler,
        context_builder=ConsumerContextBuilder(consumer),
        enable_v0_3_compat=True,
    )
    try:
        return await dispatcher.handle_requests(_starlette_request(body, headers))
    finally:
        await _settle_background_tasks()
        await handler.aclose()


def _parse_call(body):
    """(method, id) of a single JSON-RPC call; (None, None) if not parseable."""
    try:
        payload = json.loads(body)
    except ValueError:
        return None, None
    if not isinstance(payload, dict):
        return None, None
    request_id = payload.get("id")
    if isinstance(request_id, bool) or not isinstance(request_id, (str, int)):
        request_id = None
    return payload.get("method"), request_id


def _streaming_not_supported(request_id):
    body = {
        "jsonrpc": "2.0",
        "id": request_id,
        "error": {
            "code": UNSUPPORTED_OPERATION,
            "message": "Streaming is not supported by the agent",
        },
    }
    return 200, [("content-type", "application/json")], json.dumps(body).encode()


def handle_jsonrpc(env, consumer, body, headers):
    """Process a JSON-RPC body for ``consumer``.

    :param bytes body: raw request body.
    :param headers: iterable of (name, value) request headers.
    :return: (HTTP status, list of (name, value) headers, bytes body).
    """
    method, request_id = _parse_call(body)
    # The card declares no streaming; the v0.3 adapter would still answer
    # with an event stream, which cannot go through Odoo.
    if method in STREAMING_METHODS:
        return _streaming_not_supported(request_id)
    response = asyncio.run(_dispatch(env, consumer, body, list(headers)))
    if not hasattr(response, "body"):
        return _streaming_not_supported(request_id)
    response_headers = [
        (key.decode("latin-1"), value.decode("latin-1"))
        for key, value in response.raw_headers
        if key.lower() != b"content-length"
    ]
    return response.status_code, response_headers, response.body
