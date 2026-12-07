# 2026 Moval Agroingeniería
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl.html)

import re
import secrets

from odoo import _, api, fields, models
from odoo.addons.queue_job.exception import RetryableJobError
from odoo.exceptions import AccessError, ValidationError
from odoo.tools import email_normalize, email_split, html2plaintext

from .a2a_oracle import OracleError

REPLY_RE = re.compile(r"\[A2A-REPLY:([A-Za-z0-9_-]{22})\]")


class A2aTaskOracle(models.Model):
    _inherit = "a2a.task"

    route = fields.Selection(selection_add=[("oracle", "Oracle")])
    oracle_state = fields.Selection(
        [
            ("queued", "Queued"),
            ("sent", "Waiting for Email"),
            ("error", "Dispatch Failed"),
            ("answered", "Answered"),
        ],
        readonly=True,
        copy=False,
    )
    oracle_error = fields.Char(readonly=True, copy=False)
    oracle_sender = fields.Char(
        readonly=True, copy=False, groups="base.group_system",
    )

    def _a2a_record_turn(self, question, reply):
        result = super()._a2a_record_turn(question, reply)
        config = self.env["a2a.oracle"]._configuration()  # pylint: disable=protected-access
        if (
            (reply.get("meta") or {}).get("escalation")
            and config["provider"] == "chatgpt_workspace"
            and not self.oracle_state
        ):
            self._a2a_queue_oracle()
        return result

    def _a2a_queue_oracle(self):
        self.sudo().write({"oracle_state": "queued", "oracle_error": False})
        # pylint: disable=protected-access
        self.sudo().with_delay(
            identity_key="a2a-oracle:%s" % self.a2a_id,
            description="A2A oracle %s" % self.a2a_id,
            max_retries=5,
        )._a2a_job_oracle()

    def action_send_to_oracle(self):
        """Explicitly submit an existing escalation or retry a failed dispatch."""
        if not self.env.user.has_group("base.group_system"):
            raise AccessError(_("Only system administrators can submit to the oracle."))
        self._a2a_oracle_lock()
        if (
            self.state != "working"
            or self.outcome != "escalated"
            or self.oracle_state in ("sent", "answered")
            or not self.escalation_context
        ):
            raise ValidationError(_("Only an unsent escalation can be submitted."))
        oracle = self.env["a2a.oracle"]
        # pylint: disable=protected-access
        oracle._validate_configuration(oracle._configuration())
        if not self.sudo().reply_token:
            self.sudo().write({"reply_token": secrets.token_urlsafe(16)})
        self._a2a_queue_oracle()
        return True

    def _a2a_oracle_lock(self):
        self.ensure_one()
        self.flush_recordset()
        self.env.cr.execute(
            "SELECT id FROM a2a_task WHERE id = %s FOR UPDATE", [self.id],
        )
        self.invalidate_recordset()

    def _a2a_job_oracle(self):
        """The queue runs after the escalation transaction has committed."""
        self.ensure_one()
        self._a2a_oracle_lock()
        if (
            self.state != "working"
            or self.outcome != "escalated"
            or self.oracle_state != "queued"
        ):
            return
        oracle = self.env["a2a.oracle"]
        # pylint: disable=protected-access
        config = oracle._configuration()
        try:
            oracle._validate_configuration(config)
            oracle._trigger(self, config)
        except ValidationError:
            self.sudo().write({
                "oracle_state": "error",
                "oracle_error": "Oracle configuration is incomplete or disabled.",
            })
            return
        except OracleError as error:
            if error.retryable:
                raise RetryableJobError(str(error)) from error
            self.sudo().write({"oracle_state": "error", "oracle_error": str(error)})
            return
        self.sudo().write({
            "oracle_state": "sent",
            "oracle_sender": email_normalize(config["sender"]),
            "oracle_error": False,
        })

    @api.model
    def message_new(self, msg_dict, custom_values=None):
        """An email may answer a known task; it must never create an A2A task."""
        # pylint: disable=unused-argument
        matches = REPLY_RE.findall(msg_dict.get("subject") or "")
        task = self.sudo().search(
            [("reply_token", "=", matches[0])], limit=1,
        ) if len(matches) == 1 else self.browse()
        if not task:
            raise AccessError(_("Invalid oracle reply."))
        task._a2a_validate_oracle_mail(msg_dict)  # pylint: disable=protected-access
        return task

    def message_update(self, msg_dict, update_vals=None):
        # Ignore email-supplied field changes; the gateway posts the body next.
        # pylint: disable=unused-argument
        self._a2a_validate_oracle_mail(msg_dict)
        return True

    def _a2a_validate_oracle_mail(self, values):
        self.ensure_one()
        self._a2a_oracle_lock()
        matches = REPLY_RE.findall(values.get("subject") or "")
        sender = values.get("email_from") or ""
        if (
            self.state != "working"
            or self.outcome != "escalated"
            or self.oracle_state != "sent"
        ):
            raise AccessError(_("Invalid oracle reply."))
        if (
            len(matches) != 1
            or not secrets.compare_digest(matches[0], self.sudo().reply_token or "")
            or len(email_split(sender)) != 1
            or not self.sudo().oracle_sender
            or email_normalize(sender) != self.sudo().oracle_sender
        ):
            raise AccessError(_("Invalid oracle reply."))
        text = html2plaintext(values.get("body") or "").strip()
        if not text or self.sudo().reply_token in text:
            raise ValidationError(
                _("The oracle email must contain only a nonempty answer."),
            )
        return text

    @api.returns("mail.message", lambda value: value.id)
    def message_post(self, **kwargs):
        if kwargs.get("message_type") != "email":
            return super().message_post(**kwargs)
        text = self._a2a_validate_oracle_mail(kwargs)
        # Do not publish the bearer reference or subscribe the external sender.
        kwargs.update(
            subject=_("Oracle answer"),
            partner_ids=[],
            attachments=[],
            attachment_ids=[],
            subtype_xmlid="mail.mt_note",
        )
        kwargs.pop("subtype_id", None)
        message = super(A2aTaskOracle, self.with_context(
            mail_create_nosubscribe=True, mail_post_autofollow=False,
        )).message_post(**kwargs)
        # pylint: disable=protected-access
        reply = self.env["a2a.responder"].sudo()._a2a_human_reply(self, text)
        reply["data"]["source"] = "oracle"
        self._a2a_set_status(reply["state"], reply["text"], reply.get("data"))
        self.sudo().write({
            "route": "oracle", "oracle_state": "answered", "reply_token": False,
        })
        return message
