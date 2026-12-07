# Copyright 2026 Moval Agroingeniería
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl.html)
"""A2A SDK agent executor delegating the answer to ``a2a.responder``."""

import logging
import uuid
from datetime import datetime, timezone

from a2a.server.agent_execution import AgentExecutor, RequestContext
from a2a.server.tasks import TaskUpdater
from a2a.types.a2a_pb2 import (  # pylint: disable=no-name-in-module
    Message,
    Part,
    Role,
    Task,
    TaskState,
    TaskStatus,
)
from google.protobuf.json_format import MessageToDict
from google.protobuf.struct_pb2 import Value  # pylint: disable=no-name-in-module
from google.protobuf.timestamp_pb2 import (  # pylint: disable=no-name-in-module
    Timestamp,
)

from .task_store import CONSUMER_STATE_KEY

_logger = logging.getLogger(__name__)

STATES = {
    "working": TaskState.TASK_STATE_WORKING,
    "completed": TaskState.TASK_STATE_COMPLETED,
    "input_required": TaskState.TASK_STATE_INPUT_REQUIRED,
    "rejected": TaskState.TASK_STATE_REJECTED,
    "failed": TaskState.TASK_STATE_FAILED,
}


def split_parts(message):
    """Return (text, list of structured data, number of other parts)."""
    texts, data, others = [], [], 0
    for part in message.parts:
        kind = part.WhichOneof("content")
        if kind == "text":
            texts.append(part.text)
        elif kind == "data":
            data.append(MessageToDict(part.data))
        else:
            others += 1
    return "\n".join(texts), data, others


def agent_message(task_id, context_id, text, data=None):
    parts = [Part(text=text)]
    if data:
        value = Value()
        value.struct_value.update(data)
        parts.append(Part(data=value, media_type="application/json"))
    return Message(
        message_id=str(uuid.uuid4()),
        role=Role.ROLE_AGENT,
        parts=parts,
        task_id=task_id,
        context_id=context_id,
    )


class OdooAgentExecutor(AgentExecutor):
    """Run one turn of the reception agent.

    The ``a2a.task`` record is created before answering, so the turn can be
    logged on it. A blocking request is answered inline (rules or triage model);
    with ``returnImmediately`` the task is returned in ``working`` state and a
    queue job produces the answer. An escalated task stays ``working`` until a
    person (or another system) answers it from Odoo.
    """

    def __init__(self, env):
        self.env = env

    def _consumer(self, context):
        consumer_id = context.call_context.state[CONSUMER_STATE_KEY]
        return self.env["a2a.consumer"].sudo().browse(consumer_id)

    def _task(self, context, consumer):
        tasks = self.env["a2a.task"]
        current = context.current_task
        # pylint: disable=protected-access
        if current is not None:
            return tasks._a2a_find(consumer, current.id)
        timestamp = Timestamp()
        timestamp.FromDatetime(datetime.now(timezone.utc))
        submitted = Task(
            id=context.task_id,
            context_id=context.context_id,
            status=TaskStatus(
                state=TaskState.TASK_STATE_SUBMITTED,
                timestamp=timestamp,
            ),
            history=[context.message],
        )
        return tasks._a2a_store(consumer, MessageToDict(submitted))

    def _turn(self, context, task):
        """Answer of this turn: final, pending (job queued) or still pending."""
        text, data, others = split_parts(context.message)
        if others:
            _logger.info(
                "A2A task %s: %s non-text parts ignored.",
                context.task_id,
                others,
            )
        responder = self.env["a2a.responder"].sudo()
        configuration = context.configuration
        # pylint: disable=protected-access
        if task.state == "working":
            # A previous message is still being answered: keep this one with it.
            task._a2a_note_followup(text)
            return responder._a2a_pending_reply(task, followup=True)
        if configuration is not None and configuration.return_immediately:
            task.sudo().with_delay(
                description=f"A2A task {task.a2a_id}",
            )._a2a_job_process(text, data, context.message.message_id)
            return responder._a2a_pending_reply(task)
        reply = task._a2a_respond(text, data)
        task._a2a_record_turn(text, reply)
        return reply

    async def execute(self, context: RequestContext, event_queue) -> None:
        consumer = self._consumer(context)
        task = self._task(context, consumer).with_context(
            a2a_current_message_id=context.message.message_id,
        )
        reply = self._turn(context, task)
        # The task (with the incoming message) is already stored, also when it
        # is new: a status update is the only event of the turn. The message
        # may omit the contextId of an existing task: use the stored one.
        updater = TaskUpdater(event_queue, task.a2a_id, task.context_id)
        await updater.update_status(
            STATES[reply["state"]],
            agent_message(
                task.a2a_id,
                task.context_id,
                reply["text"],
                reply.get("data"),
            ),
        )

    async def cancel(self, context: RequestContext, event_queue) -> None:
        current = context.current_task
        task_id = current.id if current else context.task_id
        context_id = current.context_id if current else context.context_id
        updater = TaskUpdater(event_queue, task_id, context_id)
        await updater.cancel(agent_message(task_id, context_id, "Task canceled."))
