# 2026 Moval Agroingeniería
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl.html)

import json
import logging
import re
import secrets
import uuid
from datetime import datetime, timedelta, timezone

import psycopg2
from odoo import SUPERUSER_ID, _, api, fields, models
from odoo.exceptions import AccessError, UserError
from odoo.tools import html2plaintext, plaintext2html

_logger = logging.getLogger(__name__)

TIMESTAMP_RE = re.compile(r"(\d{4}-\d{2}-\d{2})T(\d{2}:\d{2}:\d{2})")

TASK_STATES = [
    ("submitted", "Submitted"),
    ("working", "Working"),
    ("input_required", "Input Required"),
    ("auth_required", "Authentication Required"),
    ("completed", "Completed"),
    ("canceled", "Canceled"),
    ("failed", "Failed"),
    ("rejected", "Rejected"),
    ("unspecified", "Unspecified"),
]
TASK_STATE_KEYS = {key for key, _label in TASK_STATES}
ROLES = {"ROLE_USER": "user", "ROLE_AGENT": "agent"}
NAME_MAX_LENGTH = 80
PURGE_BATCH_SIZE = 1000
# States in which a reply (from a person or another agent) still reaches the
# remote agent; afterwards the task is closed for it.
OPEN_STATES = ("submitted", "working", "input_required")
# States a responder may answer with ("working" = escalated, answer pending).
REPLY_STATES = ("working", "completed", "input_required", "rejected", "failed")


def _state_from_proto(name):
    """'TASK_STATE_INPUT_REQUIRED' -> 'input_required'."""
    key = (name or "").removeprefix("TASK_STATE_").lower()
    return key if key in TASK_STATE_KEYS else "unspecified"


def _now_rfc3339():
    return (
        datetime.now(timezone.utc)
        .isoformat(timespec="microseconds")
        .replace(
            "+00:00",
            "Z",
        )
    )


def agent_message_dict(task_id, context_id, text, data=None):
    """A2A agent message as proto JSON (same shape as the SDK produces)."""
    parts = [{"text": text}]
    if data:
        parts.append({"data": data, "mediaType": "application/json"})
    return {
        "messageId": str(uuid.uuid4()),
        "role": "ROLE_AGENT",
        "parts": parts,
        "taskId": task_id,
        "contextId": context_id,
    }


def _split_parts(parts):
    """Return (text, structured data as JSON, number of other parts)."""
    texts, data, others = [], [], 0
    for part in parts or []:
        if "text" in part:
            texts.append(part["text"])
        elif "data" in part:
            data.append(part["data"])
        else:
            others += 1
    data_json = False
    if data:
        data_json = json.dumps(
            data[0] if len(data) == 1 else data,
            indent=2,
            ensure_ascii=False,
            sort_keys=True,
        )
    return "\n".join(texts), data_json, others


class A2aTask(models.Model):
    """A2A protocol task, stored as the SDK serializes it (proto JSON)."""

    _name = "a2a.task"
    _inherit = ["mail.thread"]
    _description = "A2A Task"
    _order = "last_update_date desc, id desc"
    _rec_name = "name"
    # Readers of a task (A2A users) may log notes and answer remote agents.
    _mail_post_access = "read"

    name = fields.Char(readonly=True)
    a2a_id = fields.Char(string="Task ID", required=True, readonly=True, index=True)
    context_id = fields.Char(readonly=True, index=True)
    consumer_id = fields.Many2one(
        "a2a.consumer",
        required=True,
        readonly=True,
        index=True,
        ondelete="restrict",
    )
    state = fields.Selection(
        TASK_STATES,
        required=True,
        readonly=True,
        default="submitted",
        index=True,
        tracking=True,
    )
    outcome = fields.Selection(
        [
            ("answered", "Answered"),
            ("clarification_required", "Clarification Required"),
            ("not_found", "Not Found"),
            ("unsupported", "Unsupported"),
            ("escalated", "Escalated"),
            ("error", "Error"),
        ],
        readonly=True,
        tracking=True,
        help="Result reported to the remote agent in the structured response.",
    )
    route = fields.Selection(
        [
            ("catalog", "Catalog"),
            ("answer", "Direct Answer"),
            ("clarify", "Clarification"),
            ("escalate", "Escalation"),
            ("reject", "Rejection"),
            ("rules", "Rules (no model)"),
            ("human", "Person"),
        ],
        string="Last Route",
        readonly=True,
        help="How the last message of the remote agent was handled.",
    )
    urgency = fields.Selection(
        [("low", "Low"), ("normal", "Normal"), ("high", "High")],
        readonly=True,
        help="Urgency estimated by the triage model.",
    )
    llm_model = fields.Char(string="Model", readonly=True)
    llm_tokens = fields.Integer(
        string="Model Tokens",
        readonly=True,
        help="Tokens used by the language model on this task.",
    )
    llm_latency_ms = fields.Integer(string="Last Model Latency (ms)", readonly=True)
    escalation_date = fields.Datetime(readonly=True)
    escalation_context = fields.Json(string="Escalation Data", readonly=True)
    escalation_context_text = fields.Text(
        string="Escalation Context",
        compute="_compute_escalation_context_text",
    )
    reply_token = fields.Char(
        readonly=True,
        copy=False,
        groups="base.group_system",
        help="Secret reference that an external system must quote to answer "
        "this task.",
    )
    last_update_date = fields.Datetime(readonly=True, index=True)
    status_data = fields.Json(readonly=True)
    history_data = fields.Json(readonly=True)
    artifacts_data = fields.Json(readonly=True)
    metadata_data = fields.Json(readonly=True)
    conversation_ids = fields.One2many(
        "a2a.task.message",
        "task_id",
        readonly=True,
    )
    conversation_count = fields.Integer(compute="_compute_conversation_count")
    raw_json = fields.Text(
        string="Raw Task",
        compute="_compute_raw_json",
        groups="base.group_no_one",
    )

    _sql_constraints = [
        ("a2a_id_uniq", "unique(a2a_id)", "The A2A task ID must be unique."),
    ]

    @api.depends("conversation_ids")
    def _compute_conversation_count(self):
        for task in self:
            task.conversation_count = len(task.conversation_ids)

    @api.depends("escalation_context")
    def _compute_escalation_context_text(self):
        for task in self:
            task.escalation_context_text = (
                json.dumps(
                    task.escalation_context,
                    indent=2,
                    ensure_ascii=False,
                )
                if task.escalation_context
                else False
            )

    def _compute_raw_json(self):
        for task in self:
            task.raw_json = json.dumps(
                task._a2a_to_dict(),  # pylint: disable=protected-access
                indent=2,
                ensure_ascii=False,
            )

    # ------------------------------------------------------------------
    # Persistence API used by the A2A task store (plain dicts, no SDK types)
    # ------------------------------------------------------------------

    def _a2a_to_dict(self):
        """Return the task as the proto JSON dict produced by the SDK."""
        self.ensure_one()
        data = {"id": self.a2a_id}
        if self.context_id:
            data["contextId"] = self.context_id
        for key, value in (
            ("status", self.status_data),
            ("artifacts", self.artifacts_data),
            ("history", self.history_data),
            ("metadata", self.metadata_data),
        ):
            if value:
                data[key] = value
        return data

    @api.model
    def _a2a_find(self, consumer, a2a_id):
        """Task ``a2a_id`` if it belongs to ``consumer``; empty otherwise."""
        return self._a2a_system().search(  # pylint: disable=protected-access
            [("a2a_id", "=", a2a_id), ("consumer_id", "=", consumer.id)],
            limit=1,
        )

    def _a2a_system(self):
        """Privileged recordset; OdooBot acts for anonymous/portal requests, so
        chatter entries are not authored by the public user."""
        if self.env.user.share:
            return self.with_user(SUPERUSER_ID)
        return self.sudo()

    @api.model
    def _a2a_store(self, consumer, data):
        """Create or update the task of ``consumer`` from a proto JSON dict."""
        consumer.ensure_one()
        tasks = self._a2a_system()  # pylint: disable=protected-access
        task = tasks.search([("a2a_id", "=", data["id"])], limit=1)
        if task and task.consumer_id != consumer:
            # Task ids are global: never let a consumer overwrite another's task.
            raise AccessError(_("Task %s belongs to another consumer.", data["id"]))
        status = data.get("status") or {}
        vals = {
            "context_id": data.get("contextId") or False,
            "state": _state_from_proto(status.get("state")),
            "status_data": status or False,
            "history_data": data.get("history") or False,
            "artifacts_data": data.get("artifacts") or False,
            "metadata_data": data.get("metadata") or False,
            "last_update_date": self._parse_timestamp(status.get("timestamp")),
        }
        outcome = self._extract_outcome(status)
        if outcome:
            vals["outcome"] = outcome
        if not task:
            vals.update(
                a2a_id=data["id"],
                consumer_id=consumer.id,
                name=self._extract_name(data),
            )
            task = tasks.with_context(
                mail_create_nosubscribe=True,
                mail_create_nolog=True,
            ).create(vals)
        else:
            task.write(vals)
        task._sync_messages()  # pylint: disable=protected-access
        return task

    @api.model
    def _parse_timestamp(self, value):
        """RFC 3339 UTC timestamp (as written by protobuf) -> naive UTC datetime."""
        match = TIMESTAMP_RE.match(value or "")
        if not match:
            return fields.Datetime.now()
        return datetime.strptime(" ".join(match.groups()), "%Y-%m-%d %H:%M:%S")

    @api.model
    def _extract_name(self, data):
        for message in data.get("history") or []:
            if message.get("role") == "ROLE_USER":
                text = " ".join(_split_parts(message.get("parts"))[0].split())
                if text:
                    if len(text) > NAME_MAX_LENGTH:
                        text = text[: NAME_MAX_LENGTH - 3] + "..."
                    return text
        return data["id"]

    @api.model
    def _extract_outcome(self, status):
        """Response contract: first data part carrying a known result."""
        valid = dict(self._fields["outcome"].selection)
        parts = (status.get("message") or {}).get("parts") or []
        for part in parts:
            result = isinstance(part.get("data"), dict) and part["data"].get("result")
            if result in valid:
                return result
        return False

    def _iter_display_messages(self):
        """(reference, role, parts) of history, current status message, artifacts."""
        self.ensure_one()
        seen = set()
        status_message = (self.status_data or {}).get("message")
        for message in (self.history_data or []) + (
            [status_message] if status_message else []
        ):
            ref = message.get("messageId") or ""
            if ref in seen:
                continue
            seen.add(ref)
            yield ref, ROLES.get(message.get("role"), "agent"), message.get("parts")
        for artifact in self.artifacts_data or []:
            yield (
                "artifact:" + (artifact.get("artifactId") or ""),
                "artifact",
                artifact.get("parts"),
            )

    def _sync_messages(self):
        """Mirror the proto messages into readable lines (one per message)."""
        line_model = self.env["a2a.task.message"].sudo()
        for task in self:
            existing = {line.reference: line for line in task.sudo().conversation_ids}
            to_create = []
            for sequence, (ref, role, parts) in enumerate(
                task._iter_display_messages(),  # pylint: disable=protected-access
            ):
                text, data_json, others = _split_parts(parts)
                vals = {
                    "sequence": sequence,
                    "role": role,
                    "text": text,
                    "data_json": data_json,
                    "other_parts": others,
                }
                line = existing.get(ref)
                if not line:
                    to_create.append(dict(vals, task_id=task.id, reference=ref))
                elif any(line[field] != value for field, value in vals.items()):
                    line.write(vals)
            if to_create:
                line_model.create(to_create)

    # ------------------------------------------------------------------
    # Turns processed outside the SDK request (jobs, people, other agents)
    # ------------------------------------------------------------------

    def _a2a_set_status(self, state, text, data=None):
        """Move the task to ``state`` with an agent message, as the SDK would.

        Used when the answer is produced after the A2A request finished: the
        current status message goes to the history, like the SDK does.
        """
        self.ensure_one()
        task_data = self._a2a_to_dict()
        status = task_data.get("status") or {}
        history = list(task_data.get("history") or [])
        if status.get("message"):
            history.append(status["message"])
        task_data["history"] = history
        task_data["status"] = {
            "state": "TASK_STATE_" + state.upper(),
            "message": agent_message_dict(
                self.a2a_id,
                self.context_id,
                text,
                data,
            ),
            "timestamp": _now_rfc3339(),
        }
        # pylint: disable=protected-access
        return self.env["a2a.task"]._a2a_store(self.consumer_id, task_data)

    def _a2a_respond(self, text, data):
        """Ask the responder for the answer to a message of the remote agent.

        Never fails for a programming error: the remote agent gets a generic
        failure. Database errors are re-raised (the transaction is unusable).
        """
        self.ensure_one()
        responder = self.env["a2a.responder"].sudo()
        try:
            # pylint: disable=protected-access
            reply = responder._a2a_respond(self.consumer_id, self, text, data)
            if reply.get("state") not in REPLY_STATES or not reply.get("text"):
                raise ValueError(f"Invalid responder reply: {reply!r}")
            return reply
        except psycopg2.Error:
            raise
        except Exception:  # pylint: disable=broad-except
            _logger.exception("A2A responder failed on task %s", self.a2a_id)
            return {
                "state": "failed",
                "text": "Internal error while answering. Please try again later.",
                "data": {"result": "error"},
                "meta": {"route": "rules", "reason": "Responder error."},
            }

    def _a2a_job_process(self, text, data, message_id=None):
        """Queue job: answer a message received with ``returnImmediately``."""
        self.ensure_one()
        if self.state not in OPEN_STATES:
            return "Task %s already closed (%s)." % (self.a2a_id, self.state)
        task = self.with_context(a2a_current_message_id=message_id)
        reply = task._a2a_respond(text, data)  # pylint: disable=protected-access
        self._a2a_set_status(reply["state"], reply["text"], reply.get("data"))
        self._a2a_record_turn(text, reply)  # pylint: disable=protected-access
        return "Task %s: %s." % (self.a2a_id, reply["state"])

    def _a2a_record_turn(self, question, reply):
        """Store the triage decision and log the turn in the chatter."""
        self.ensure_one()
        meta = reply.get("meta") or {}
        vals = {}
        for key in ("route", "urgency", "llm_model"):
            if meta.get(key):
                vals[key] = meta[key]
        if meta.get("tokens"):
            vals["llm_tokens"] = self.llm_tokens + meta["tokens"]
        if meta.get("latency_ms"):
            vals["llm_latency_ms"] = meta["latency_ms"]
        context = meta.get("escalation")
        if context:
            vals.update(
                escalation_context=context,
                escalation_date=fields.Datetime.now(),
            )
            if not self.sudo().reply_token:
                vals["reply_token"] = secrets.token_urlsafe(16)
        if vals:
            self.sudo().write(vals)
        self._a2a_post_note(self._a2a_turn_note(question, reply, meta))

    def _a2a_note_followup(self, question):
        self._a2a_post_note(
            _(
                "<b>Remote agent</b> (request still pending): %s",
                plaintext2html(question or "-"),
            ),
        )

    def _a2a_turn_note(self, question, reply, meta):
        lines = [
            _("<b>Remote agent</b>: %s", plaintext2html(question or "-")),
            _(
                "<b>Route</b>: %(route)s%(model)s%(urgency)s",
                route=meta.get("route") or "rules",
                model=(
                    _(
                        " (model %(model)s, %(ms)s ms, %(tokens)s tokens)",
                        model=meta["llm_model"],
                        ms=meta.get("latency_ms") or 0,
                        tokens=meta.get("tokens") or 0,
                    )
                    if meta.get("llm_model")
                    else ""
                ),
                urgency=(
                    _(", urgency %s", meta["urgency"]) if meta.get("urgency") else ""
                ),
            ),
        ]
        if meta.get("reason"):
            lines.append(_("<b>Reason</b>: %s", plaintext2html(meta["reason"])))
        lines.append(
            _(
                "<b>Answer</b> (%(state)s): %(text)s",
                state=reply["state"],
                text=plaintext2html(reply["text"]),
            ),
        )
        if meta.get("escalation"):
            lines.append(
                _(
                    "<b>Escalated</b>: answer with <i>Send message</i> to reply to "
                    "the remote agent (a <i>Log note</i> stays internal).",
                ),
            )
        return "<br/>".join(lines)

    def _a2a_post_note(self, body):
        self.ensure_one()
        return (
            self.with_user(SUPERUSER_ID)
            .with_context(a2a_internal_post=True, mail_create_nosubscribe=True)
            .message_post(
                body=body,
                subtype_xmlid="mail.mt_note",
                message_type="comment",
            )
        )

    # ------------------------------------------------------------------
    # Chatter: a message sent by a person answers the remote agent
    # ------------------------------------------------------------------

    @api.returns("mail.message", lambda value: value.id)
    def message_post(self, **kwargs):
        reply = self._a2a_is_chatter_reply(kwargs)
        if reply and self.state not in OPEN_STATES:
            raise UserError(
                _(
                    "This task is closed for the remote agent (%s): use Log note "
                    "for internal comments.",
                    dict(TASK_STATES).get(self.state),
                ),
            )
        message = super().message_post(**kwargs)
        if reply:
            self._a2a_reply_from_chatter(message)
        return message

    def _a2a_is_chatter_reply(self, post_values):
        """Whether a post is a *Send message* of an employee (not a note)."""
        if (
            len(self) != 1
            or self.env.context.get("a2a_internal_post")
            or self.env.user.share
            or post_values.get("message_type", "notification") != "comment"
        ):
            return False
        comment = self.env.ref("mail.mt_comment")
        subtype_id = post_values.get("subtype_id")
        if not subtype_id and post_values.get("subtype_xmlid"):
            subtype_id = self.env.ref(post_values["subtype_xmlid"]).id
        return subtype_id == comment.id

    def _a2a_reply_from_chatter(self, message):
        """The *Send message* of an employee becomes the A2A answer."""
        text = html2plaintext(message.body or "").strip()
        if not text:
            return
        # pylint: disable=protected-access
        reply = self.env["a2a.responder"].sudo()._a2a_human_reply(self, text)
        self._a2a_set_status(reply["state"], reply["text"], reply.get("data"))
        self.sudo().write({"route": "human"})

    # ------------------------------------------------------------------
    # Retention
    # ------------------------------------------------------------------

    @api.model
    def _cron_purge(self):
        """Delete tasks older than the configured retention (0 = keep all)."""
        param = self.env["ir.config_parameter"].sudo()
        try:
            days = int(param.get_param("agent2agent.retention_days", 0) or 0)
        except ValueError:
            _logger.warning("Invalid agent2agent.retention_days; nothing purged.")
            return
        if days <= 0:
            return
        limit_date = fields.Datetime.now() - timedelta(days=days)
        domain = [("last_update_date", "<", limit_date)]
        purged = 0
        tasks = self.sudo().search(domain, limit=PURGE_BATCH_SIZE)
        while tasks:
            purged += len(tasks)
            tasks.unlink()
            tasks = self.sudo().search(domain, limit=PURGE_BATCH_SIZE)
        if purged:
            _logger.info("Purged %s A2A tasks older than %s days.", purged, days)
