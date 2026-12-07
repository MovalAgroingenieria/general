# 2026 Moval Agroingeniería
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl.html)

import secrets
import uuid
from email.message import EmailMessage
from unittest.mock import patch

import httpx
from odoo.addons.queue_job.exception import RetryableJobError
from odoo.addons.queue_job.tests.common import trap_jobs
from odoo.exceptions import AccessError, ValidationError
from odoo.tests import TransactionCase, tagged

HTTP_POST = "odoo.addons.agent2agent.models.a2a_oracle.httpx.post"


@tagged("post_install", "-at_install")
class TestOracle(TransactionCase):
    # Each public method covers a separate oracle/mail regression.
    # pylint: disable=too-many-public-methods
    @classmethod
    def setUpClass(cls):
        # Odoo initializes env dynamically in TransactionCase.setUpClass.
        # pylint: disable=unsubscriptable-object
        super().setUpClass()
        cls.param = cls.env["ir.config_parameter"].sudo()
        for key, value in {
            "provider": "chatgpt_workspace",
            "channel_id": "agtch_test",
            "access_token": "test-token-not-a-credential",
            "reply_email": "a2a-oracle@example.com",
            "sender": "oracle@example.com",
        }.items():
            cls.param.set_param("agent2agent.oracle_" + key, value)
        cls.consumer = cls.env["a2a.consumer"].create({
            "partner_id": cls.env["res.partner"].create({"name": "Oracle Test"}).id,
        })

    def setUp(self):
        super().setUp()
        self.task = self.env["a2a.task"].create({
            "a2a_id": str(uuid.uuid4()),
            "consumer_id": self.consumer.id,
            "state": "working",
            "outcome": "escalated",
            "oracle_state": "queued",
            "reply_token": secrets.token_urlsafe(16),
            "escalation_context": {"question": "What are your opening hours?"},
        })

    def _dispatch(self):
        # pylint: disable=protected-access
        with patch(HTTP_POST, return_value=httpx.Response(202)) as post:
            self.task._a2a_job_oracle()
        return post

    def _mail(self, **overrides):
        values = {
            "subject": "[A2A-REPLY:%s]" % self.task.reply_token,
            "email_from": "Oracle <oracle@example.com>",
            "body": "<p>Open from 8 to 15.</p>",
            "message_type": "email",
        }
        values.update(overrides)
        return values

    def test_dispatch_once_and_stable_identity(self):
        # pylint: disable=protected-access
        post = self._dispatch()
        self.assertEqual(self.task.oracle_state, "sent")
        self.assertEqual(self.task.oracle_sender, "oracle@example.com")
        request = post.call_args.kwargs
        self.assertIn(self.task.reply_token, request["json"]["input"])
        self.assertEqual(
            request["headers"]["Idempotency-Key"],
            request["json"]["conversation_key"],
        )
        with patch(HTTP_POST) as duplicate:
            self.task._a2a_job_oracle()
        duplicate.assert_not_called()

    def test_network_retry_uses_same_key(self):
        # pylint: disable=protected-access
        with patch(HTTP_POST, side_effect=httpx.ConnectError("offline")) as first:
            with self.assertRaises(RetryableJobError):
                self.task._a2a_job_oracle()
        self.assertEqual(self.task.oracle_state, "queued")
        second = self._dispatch()
        self.assertEqual(
            first.call_args.kwargs["headers"]["Idempotency-Key"],
            second.call_args.kwargs["headers"]["Idempotency-Key"],
        )

    def test_http_failures(self):
        # pylint: disable=protected-access
        for status in (429, 500):
            with patch(HTTP_POST, return_value=httpx.Response(status)):
                with self.assertRaises(RetryableJobError):
                    self.task._a2a_job_oracle()
        with patch(HTTP_POST, return_value=httpx.Response(401, text="secret")):
            self.task._a2a_job_oracle()
        self.assertEqual(self.task.oracle_state, "error")
        self.assertEqual(self.task.oracle_error, "Oracle HTTP 401.")
        self.assertEqual(self.task.state, "working")

    def test_invalid_config_and_disabled_provider(self):
        # pylint: disable=protected-access
        self.param.set_param("agent2agent.oracle_provider", "manual")
        with patch(HTTP_POST) as post:
            self.task._a2a_job_oracle()
        post.assert_not_called()
        self.assertEqual(self.task.oracle_state, "error")

    def test_closed_task_not_dispatched(self):
        # pylint: disable=protected-access
        self.task.write({"state": "canceled"})
        with patch(HTTP_POST) as post:
            self.task._a2a_job_oracle()
        post.assert_not_called()

    def test_escalation_enqueues_once_and_manual_does_not(self):
        # pylint: disable=protected-access
        self.task.write({"oracle_state": False})
        reply = {
            "state": "working", "text": "Escalated.",
            "meta": {"escalation": {"question": "Help"}},
        }
        with trap_jobs() as trap:
            self.task._a2a_record_turn("Help", reply)
            self.task._a2a_record_turn("Help", reply)
            trap.assert_jobs_count(1)
        self.task.write({"oracle_state": False})
        self.param.set_param("agent2agent.oracle_provider", "manual")
        with trap_jobs() as trap:
            self.task._a2a_record_turn("Help", reply)
            trap.assert_jobs_count(0)

    def test_email_gateway_alias_completes_original_task(self):
        # pylint: disable=protected-access
        self._dispatch()
        token = self.task.reply_token
        count = self.env["a2a.task"].search_count([])
        mail = EmailMessage()
        mail["From"] = "Oracle <oracle@example.com>"
        mail["To"] = "a2a-oracle@example.com"
        mail["Subject"] = "[A2A-REPLY:%s]" % token
        mail["Message-ID"] = "<%s@example.com>" % uuid.uuid4()
        mail.set_content("Open from 8 to 15.")
        with patch(
            "odoo.addons.base.models.ir_mail_server.IrMailServer.send_email",
        ) as outgoing:
            task_id = self.env["mail.thread"].message_process(None, mail.as_bytes())
        outgoing.assert_not_called()
        self.assertEqual(task_id, self.task.id)
        self.assertEqual(self.env["a2a.task"].search_count([]), count)
        self.assertEqual(self.task.state, "completed")
        self.assertEqual(self.task.route, "oracle")
        self.assertEqual(self.task.oracle_state, "answered")
        self.assertFalse(self.task.reply_token)
        data = self.task._a2a_to_dict()
        self.assertEqual(
            data["status"]["message"]["parts"][1]["data"]["source"], "oracle",
        )
        self.assertNotIn(token, str(data))
        self.assertFalse(self.task.message_follower_ids)
        self.assertNotIn(token, str(self.task.message_ids.mapped("subject")))

    def test_invalid_sender_token_and_thread(self):
        self._dispatch()
        before = self.task.message_ids
        for changes in (
            {"email_from": "intruder@example.com"},
            {"email_from": "oracle@example.com, intruder@example.com"},
            {"subject": "[A2A-REPLY:%s]" % secrets.token_urlsafe(16)},
            {"subject": "No token"},
            {"subject": self._mail()["subject"] * 2},
        ):
            with self.assertRaises(AccessError):
                self.task.message_post(**self._mail(**changes))
        self.assertEqual(self.task.state, "working")
        self.assertEqual(self.task.message_ids, before)

    def test_mail_cannot_create_task(self):
        with self.assertRaises(AccessError):
            self.env["a2a.task"].message_new(self._mail(subject="Unknown"))

    def test_wrong_thread_rejected(self):
        self._dispatch()
        other = self.task.copy({"a2a_id": str(uuid.uuid4())})
        with self.assertRaises(AccessError):
            other.message_update(self._mail())

    def test_late_reply_and_replay_rejected(self):
        self._dispatch()
        values = self._mail()
        self.task.message_post(**values)
        with self.assertRaises(AccessError):
            self.task.message_post(**values)

    def test_human_can_answer_before_oracle(self):
        self._dispatch()
        values = self._mail()
        self.task.message_post(
            body="Human answer",
            message_type="comment",
            subtype_xmlid="mail.mt_comment",
        )
        self.assertEqual(self.task.state, "completed")
        self.assertEqual(self.task.route, "human")
        with self.assertRaises(AccessError):
            self.task.message_post(**values)

    def test_empty_or_secret_body_rejected(self):
        self._dispatch()
        for body in ("", "<p> </p>", "<p>%s</p>" % self.task.reply_token):
            with self.assertRaises(ValidationError):
                self.task.message_post(**self._mail(body=body))

    def test_note_does_not_answer(self):
        self._dispatch()
        self.task.message_post(
            body="Internal", message_type="comment", subtype_xmlid="mail.mt_note",
        )
        self.assertEqual(self.task.state, "working")

    def test_validate_settings(self):
        # pylint: disable=protected-access
        oracle = self.env["a2a.oracle"]
        config = oracle._configuration()
        oracle._validate_configuration(config)
        for key, value in (
            ("channel_id", "../wrong"), ("access_token", ""),
            ("reply_email", "invalid"), ("sender", "one@x.com, two@x.com"),
        ):
            with self.assertRaises(ValidationError):
                oracle._validate_configuration(dict(config, **{key: value}))

    def test_submit_existing_escalation(self):
        self.task.write({"oracle_state": False, "reply_token": False})
        with trap_jobs() as trap:
            self.task.action_send_to_oracle()
            trap.assert_jobs_count(1)
        self.assertEqual(self.task.oracle_state, "queued")
        self.assertEqual(len(self.task.reply_token), 22)

    def test_submit_requires_administrator(self):
        user = self.env["res.users"].create({
            "name": "A2A Reader", "login": "oracle-test-reader",
            "groups_id": [(6, 0, [
                self.env.ref("base.group_user").id,
                self.env.ref("agent2agent.group_a2a_user").id,
            ])],
        })
        with self.assertRaises(AccessError):
            self.task.with_user(user).action_send_to_oracle()
        with self.assertRaises(AccessError):
            self.task.with_user(user).read(["reply_token", "oracle_sender"])

    def test_submit_rejects_sent_or_closed(self):
        self._dispatch()
        with self.assertRaises(ValidationError):
            self.task.action_send_to_oracle()
        self.task.write({"state": "canceled", "oracle_state": False})
        with self.assertRaises(ValidationError):
            self.task.action_send_to_oracle()

    def test_routed_update_requires_matching_token(self):
        self._dispatch()
        self.assertTrue(self.task.message_update(self._mail()))
        self.assertEqual(self.task.state, "working")
        self.task.message_post(**self._mail())
        self.assertEqual(self.task.state, "completed")

    def test_attachments_do_not_reach_remote_agent(self):
        self._dispatch()
        message = self.task.message_post(**self._mail(
            attachments=[("internal.txt", b"private notes")],
        ))
        self.assertFalse(message.attachment_ids)
        self.assertNotIn("private notes", str(self.task.status_data))
