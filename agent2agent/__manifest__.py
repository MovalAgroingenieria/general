# 2026 Moval Agroingeniería
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl.html)

{
    "name": "Agent2Agent (A2A) Reception",
    "summary": "A2A protocol endpoint for agent-to-agent communication",
    "version": "16.0.1.1.0",
    "category": "Tools",
    "website": "https://www.moval.es",
    "author": "Moval Agroingeniería",
    "license": "AGPL-3",
    "depends": ["mail", "queue_job"],
    "external_dependencies": {
        "python": [
            "a2a-sdk>=1.3.0,<1.4",
            "starlette",
            "sse-starlette",
            "httpx",
         ],
    },
    "data": [
        "security/agent2agent_groups.xml",
        "security/ir.model.access.csv",
        "data/ir_cron.xml",
        "data/queue_job_data.xml",
        "data/mail_alias_data.xml",
        "views/a2a_task_views.xml",
        "views/a2a_consumer_views.xml",
        "views/a2a_resource_views.xml",
        "views/res_config_settings_views.xml",
        "views/res_partner_views.xml",
        "wizard/a2a_consumer_key_show_views.xml",
        "views/agent2agent_menus.xml",
    ],
    "demo": ["demo/a2a_resource_demo.xml"],
    "assets": {
        "web.assets_backend": [
            "agent2agent/static/lib/agent2agent_iconset/iconset.css",
        ],
        "web.assets_frontend": [
            "agent2agent/static/lib/agent2agent_iconset/iconset.css",
        ],
        "web.report_assets_common": [
            "agent2agent/static/lib/agent2agent_iconset/iconset.css",
        ],
    },
}
