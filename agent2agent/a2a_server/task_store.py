# Copyright 2026 Moval Agroingeniería
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl.html)
"""A2A SDK task store backed by the ``a2a.task`` Odoo model."""

import base64
import binascii

from a2a.server.context import ServerCallContext
from a2a.server.tasks import TaskStore
from a2a.types.a2a_pb2 import (  # pylint: disable=no-name-in-module
    ListTasksRequest,
    ListTasksResponse,
    Task,
    TaskState,
)
from a2a.utils.constants import DEFAULT_LIST_TASKS_PAGE_SIZE
from a2a.utils.errors import InvalidParamsError
from google.protobuf.json_format import MessageToDict, ParseDict

CONSUMER_STATE_KEY = "a2a_consumer_id"


def task_to_dict(task):
    return MessageToDict(task)


def task_from_dict(data):
    return ParseDict(data, Task(), ignore_unknown_fields=True)


def record_to_task(record):
    return task_from_dict(record._a2a_to_dict())  # pylint: disable=protected-access


class OdooTaskStore(TaskStore):
    """Persist SDK tasks in Odoo, isolated per authenticated consumer.

    Every call runs synchronously on the Odoo cursor of the current request,
    inside the event loop of that same thread.
    """

    def __init__(self, env):
        self.env = env

    def _consumer(self, context):
        consumer_id = context.state.get(CONSUMER_STATE_KEY) if context else None
        if not consumer_id:
            raise PermissionError("A2A call without an authenticated consumer.")
        return self.env["a2a.consumer"].sudo().browse(consumer_id)

    def _tasks(self):
        return self.env["a2a.task"].sudo()

    async def save(self, task: Task, context: ServerCallContext) -> None:
        # pylint: disable=protected-access
        self._tasks()._a2a_store(self._consumer(context), task_to_dict(task))

    async def get(self, task_id: str, context: ServerCallContext) -> Task | None:
        # pylint: disable=protected-access
        record = self._tasks()._a2a_find(self._consumer(context), task_id)
        return record_to_task(record) if record else None

    async def delete(self, task_id: str, context: ServerCallContext) -> None:
        # pylint: disable=protected-access
        self._tasks()._a2a_find(self._consumer(context), task_id).unlink()

    async def list(
        self,
        params: ListTasksRequest,
        context: ServerCallContext,
    ) -> ListTasksResponse:
        domain = [("consumer_id", "=", self._consumer(context).id)]
        if params.context_id:
            domain.append(("context_id", "=", params.context_id))
        if params.status:
            state = TaskState.Name(params.status).removeprefix("TASK_STATE_").lower()
            domain.append(("state", "=", state))
        if params.HasField("status_timestamp_after"):
            after = params.status_timestamp_after.ToDatetime()
            domain.append(("last_update_date", ">=", after))
        tasks = self._tasks()
        total = tasks.search_count(domain)
        offset = _decode_page_token(params.page_token)
        page_size = params.page_size or DEFAULT_LIST_TASKS_PAGE_SIZE
        records = tasks.search(domain, offset=offset, limit=page_size)
        next_offset = offset + len(records)
        return ListTasksResponse(
            tasks=[record_to_task(record) for record in records],
            next_page_token=(
                _encode_page_token(next_offset) if next_offset < total else ""
            ),
            page_size=page_size,
            total_size=total,
        )


def _encode_page_token(offset):
    return base64.urlsafe_b64encode(f"offset:{offset}".encode()).decode()


def _decode_page_token(token):
    if not token:
        return 0
    try:
        prefix, value = base64.urlsafe_b64decode(token.encode()).decode().split(":")
        offset = int(value)
    except (binascii.Error, UnicodeDecodeError, ValueError) as exc:
        raise InvalidParamsError(message="Invalid page token") from exc
    if prefix != "offset" or offset < 0:
        raise InvalidParamsError(message="Invalid page token")
    return offset
