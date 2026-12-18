# 2026 Moval Agroingeniería
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl.html).

import logging

import psycopg2

from odoo.tools.sql import column_exists, table_exists

_logger = logging.getLogger(__name__)

# Partners linked to a company (res.company) keep their contact data.
COMPANY_PARTNERS = "SELECT partner_id FROM res_company WHERE partner_id IS NOT NULL"

# System users created by the base module keep their login; their partners
# (OdooBot, public user, user templates) also keep their name and contact data.
# The administrator partner is anonymized because it usually holds the data of
# a real person.
SYSTEM_USERS = (
    "user_root",
    "user_admin",
    "default_user",
    "public_user",
    "template_portal_user_id",
)

SYSTEM_PARTNERS = """
    SELECT res_id FROM ir_model_data
    WHERE model = 'res.partner' AND module = 'base'
        AND name IN ('partner_root', 'public_partner')
    UNION
    SELECT u.partner_id FROM res_users u
    JOIN ir_model_data d ON d.res_id = u.id
        AND d.model = 'res.users' AND d.module = 'base'
    WHERE d.name IN ('user_root', 'default_user', 'public_user',
        'template_portal_user_id')
"""

EXCLUDED_PARTNERS = f"{COMPANY_PARTNERS} UNION {SYSTEM_PARTNERS}"

DEMO_PASSWORD_HASH = (
    "$pbkdf2-sha512$25000$vTfGOIfw/l8r5ZzTuleKsQ$QE3I/BI33e7y0hRt7Q.Bs8vJG"
    "HaU05Plu0yGZFNxtD5/0ijwZ33iCscUvzCHs6lu4M5rhMWFgiZrgtdhlePHkg"
)

SECRET_CONFIG_PARAMETERS = (
    "google_calendar_client_id",
    "google_calendar_client_secret",
    "google_gmail_client_id",
    "google_gmail_client_secret",
    "microsoft_calendar_client_id",
    "microsoft_calendar_client_secret",
    "microsoft_outlook_client_id",
    "microsoft_outlook_client_secret",
    "base_geolocalize.google_map_api_key",
    "google_maps.signed_static_api_key",
    "google_maps.signed_static_api_secret",
    "mail.twilio_account_token",
)

# Columns holding tokens/secrets that are wiped when the column exists.
SECRET_COLUMNS = {
    "res_users": (
        "totp_secret",
        "microsoft_calendar_rtoken",
        "microsoft_calendar_token",
        "microsoft_calendar_token_validity",
    ),
    "res_users_settings": (
        "google_calendar_rtoken",
        "google_calendar_token",
        "google_calendar_token_validity",
        "google_calendar_sync_token",
        "microsoft_calendar_sync_token",
    ),
    "fetchmail_server": (
        "password",
        "google_gmail_refresh_token",
        "google_gmail_access_token",
        "google_gmail_access_token_expiration",
        "microsoft_outlook_refresh_token",
        "microsoft_outlook_access_token",
        "microsoft_outlook_access_token_expiration",
    ),
}

# Stored computed fields of res.partner depending on anonymized columns.
PARTNER_FIELDS_TO_RECOMPUTE = (
    "complete_name",
    "commercial_company_name",
    "email_normalized",
    "phone_sanitized",
)


def _execute(cr, label, queries):
    try:
        with cr.savepoint():
            for query, params in queries:
                cr.execute(query, params)
    except psycopg2.Error:
        _logger.exception("Transform database in demo: '%s' failed", label)
    else:
        _logger.info("Transform database in demo: '%s' done", label)


def _partner_names(cr):
    if column_exists(cr, "res_partner", "firstname"):
        individuals = """
            UPDATE res_partner SET firstname = 'María', lastname = 'Demo'
            WHERE is_company IS NOT TRUE AND id NOT IN (%s)
        """
    else:
        individuals = """
            UPDATE res_partner SET name = 'María Demo'
            WHERE is_company IS NOT TRUE AND id NOT IN (%s)
        """
    return [(individuals % EXCLUDED_PARTNERS, None)]


def _company_names(cr):
    truncated_name = (
        "CONCAT(SUBSTRING(name, 1, 3), SUBSTRING(name, POSITION(',' IN name), 5))"
    )
    queries = [
        (
            f"UPDATE res_partner SET name = {truncated_name} WHERE is_company",
            None,
        ),
        (
            """
            UPDATE res_company SET name = CASE WHEN id = 1
                THEN 'Compañía Demo' ELSE CONCAT('Compañía Demo ', id) END
            """,
            None,
        ),
        (
            """
            UPDATE res_partner p SET name = c.name
            FROM res_company c WHERE c.partner_id = p.id
            """,
            None,
        ),
    ]
    if column_exists(cr, "res_partner", "firstname"):
        queries.append(
            (
                """
                UPDATE res_partner SET lastname = name, firstname = NULL
                WHERE is_company
                """,
                None,
            )
        )
    return queries


def _contact_data():
    query = f"""
        UPDATE res_partner SET
            mobile = '669 93 74 66',
            phone = '868 45 30 90',
            email = 'info@moval.es',
            vat = 'ESA00000000'
        WHERE id NOT IN ({EXCLUDED_PARTNERS})
    """
    return [(query, None)]


def _bank_accounts():
    query = """
        UPDATE res_partner_bank SET
            acc_number = CONCAT('ES00 0000 0000 ', LPAD(id::text, 10, '0')),
            sanitized_acc_number = CONCAT('ES0000000000', LPAD(id::text, 10, '0')),
            acc_holder_name = NULL
    """
    return [(query, None)]


def _users():
    query = """
        UPDATE res_users SET login = CONCAT('demo', id)
        WHERE id NOT IN (
            SELECT res_id FROM ir_model_data
            WHERE model = 'res.users' AND module = 'base' AND name IN %s
        )
    """
    return [
        (
            "UPDATE res_users SET password = %s WHERE password IS NOT NULL",
            (DEMO_PASSWORD_HASH,),
        ),
        (query, (SYSTEM_USERS,)),
    ]


def _secrets(cr):
    queries = [
        (
            "DELETE FROM ir_config_parameter WHERE key IN %s",
            (SECRET_CONFIG_PARAMETERS,),
        )
    ]
    if table_exists(cr, "res_users_apikeys"):
        queries.append(("DELETE FROM res_users_apikeys", None))
    for table, columns in SECRET_COLUMNS.items():
        if not table_exists(cr, table):
            continue
        for column in columns:
            if column_exists(cr, table, column):
                queries.append((f'UPDATE "{table}" SET "{column}" = NULL', None))
    return queries


def _mail_servers(cr):
    queries = [
        ("DELETE FROM ir_mail_server", None),
        (
            """
            INSERT INTO ir_mail_server (name, smtp_host, smtp_port,
                smtp_encryption, smtp_user, smtp_pass, active, sequence,
                smtp_authentication, smtp_debug)
            VALUES ('smtp_inactive', 'fake_host', 55555, 'none', 'fake_user',
                'nopassword', True, 10, 'login', False)
            """,
            None,
        ),
    ]
    if table_exists(cr, "fetchmail_server"):
        queries.append(
            (
                """
                UPDATE fetchmail_server SET active = False, state = 'draft',
                    server = 'fake_host', "user" = 'fake_user'
                """,
                None,
            )
        )
    if table_exists(cr, "mail_mail"):
        queries.append(
            (
                "UPDATE mail_mail SET state = 'cancel' WHERE state = 'outgoing'",
                None,
            )
        )
    return queries


def _crons():
    query = """
        UPDATE ir_cron SET active = False
        WHERE id NOT IN (
            SELECT res_id FROM ir_model_data
            WHERE model = 'ir.cron' AND module = 'base'
        )
    """
    return [(query, None)]


def _recompute_partners(env):
    env.invalidate_all()
    partner_model = env["res.partner"].with_context(active_test=False)
    partners = partner_model.search([])
    if "firstname" in partner_model._fields:
        env.cr.execute(EXCLUDED_PARTNERS)
        excluded_ids = {row[0] for row in env.cr.fetchall()}
        individuals = partners.filtered(
            lambda p: not p.is_company and p.id not in excluded_ids
        )
        env.add_to_compute(partner_model._fields["name"], individuals)
    for fname in PARTNER_FIELDS_TO_RECOMPUTE:
        field = partner_model._fields.get(fname)
        if field and field.store and field.compute:
            env.add_to_compute(field, partners)
    env.flush_all()


def post_init_hook(env):
    cr = env.cr
    _execute(cr, "partner names", _partner_names(cr))
    _execute(cr, "company names", _company_names(cr))
    _execute(cr, "phone, mobile, email and VAT", _contact_data())
    _execute(cr, "bank accounts", _bank_accounts())
    _execute(cr, "users password and login", _users())
    _execute(cr, "tokens and secrets", _secrets(cr))
    _execute(cr, "mail servers and mail queue", _mail_servers(cr))
    _execute(cr, "scheduled actions", _crons())
    try:
        with cr.savepoint():
            _recompute_partners(env)
    except Exception:  # pylint: disable=broad-exception-caught
        env.invalidate_all(flush=False)
        _logger.exception("Transform database in demo: partner recompute failed")
