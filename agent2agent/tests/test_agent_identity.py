# 2026 Moval Agroingeniería
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl.html)

from odoo.tests import TransactionCase, tagged

from ..a2a_server.card import DEFAULT_AGENT_DESCRIPTION, build_agent_card
from ..models.res_company import AGENT_COMPANY_PARAM


@tagged("post_install", "-at_install")
class TestAgentIdentity(TransactionCase):
    @classmethod
    def setUpClass(cls):
        # Odoo initializes env dynamically in TransactionCase.setUpClass.
        # pylint: disable=unsubscriptable-object
        super().setUpClass()
        cls.env["res.lang"]._activate_lang("es_ES")  # pylint: disable=protected-access
        cls.param = cls.env["ir.config_parameter"].sudo()
        cls.param.set_param("agent2agent.agent_name", "{company} Agent")
        cls.public_company = cls.env.ref("base.public_user").company_id
        cls.other_company = cls.env["res.company"].create(
            {
                "name": "A2A Other Company",
                "a2a_agent_description": "Agent of {company}.",
                "a2a_agent_instructions": "Open on Mondays at {company}.",
            }
        )
        cls.other_company.update_field_translations(
            "a2a_agent_description",
            {"es_ES": "Agente de {company}."},
        )
        cls.consumer = cls.env["a2a.consumer"].create(
            {
                "partner_id": cls.env["res.partner"]
                .create({"name": "Identity Test"})
                .id,
            }
        )

    def _card(self, lang="en_US"):
        return build_agent_card(self.env(context=dict(self.env.context, lang=lang)))

    def test_card_uses_agent_company_in_requested_language(self):
        self.param.set_param(AGENT_COMPANY_PARAM, str(self.other_company.id))
        self.assertNotEqual(self.env.company, self.other_company)
        card = self._card()
        self.assertEqual(card.name, "A2A Other Company Agent")
        self.assertEqual(card.description, "Agent of A2A Other Company.")
        self.assertEqual(card.provider.organization, "A2A Other Company")
        self.assertEqual(
            self._card("es_ES").description,
            "Agente de A2A Other Company.",
        )

    def test_triage_knowledge_comes_from_agent_company(self):
        self.param.set_param(AGENT_COMPANY_PARAM, str(self.other_company.id))
        # pylint: disable=protected-access
        messages = self.env["a2a.responder"]._triage_messages(
            self.consumer,
            self.env["a2a.task"],
            "When are you open?",
            self.env["a2a.resource"],
        )
        self.assertIn("Open on Mondays at A2A Other Company.", messages[0]["content"])

    def test_agent_company_falls_back_to_public_user_company(self):
        self.env.cr.execute("SELECT COALESCE(MAX(id), 0) + 1000 FROM res_company")
        missing_id = self.env.cr.fetchone()[0]
        for value in (False, "not-an-id", str(missing_id)):
            self.param.set_param(AGENT_COMPANY_PARAM, value)
            # pylint: disable=protected-access
            company = self.env["res.company"]._a2a_agent_company()
            self.assertEqual(company, self.public_company, value)

    def test_empty_description_uses_default(self):
        self.param.set_param(AGENT_COMPANY_PARAM, str(self.other_company.id))
        self.other_company.a2a_agent_description = "  "
        self.assertEqual(
            self._card().description,
            DEFAULT_AGENT_DESCRIPTION.replace("{company}", "A2A Other Company"),
        )

    def test_settings_edit_the_agent_company(self):
        self.param.set_param(AGENT_COMPANY_PARAM, str(self.other_company.id))
        settings = self.env["res.config.settings"].create({})
        self.assertEqual(settings.a2a_company_id, self.other_company)
        self.assertEqual(settings.a2a_agent_description, "Agent of {company}.")
        settings.a2a_company_id = self.public_company
        settings.a2a_agent_description = "Public agent of {company}."
        settings.execute()
        self.assertEqual(
            self.param.get_param(AGENT_COMPANY_PARAM),
            str(self.public_company.id),
        )
        self.assertEqual(
            self.public_company.a2a_agent_description,
            "Public agent of {company}.",
        )
        self.assertEqual(
            self.other_company.a2a_agent_description,
            "Agent of {company}.",
        )
