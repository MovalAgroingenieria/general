This module transforms the database into a demo database when it is
installed, anonymizing personal and sensitive data.

**WARNING: the installation of this module will irreversibly modify the
database. Never install it in a production database.**

.. list-table:: Transformations
   :widths: 40 60
   :header-rows: 1

   * - Data
     - Result
   * - Person names
     - María Demo (second last name is kept). The name order follows the
       *partner_firstname* configuration when it is installed
   * - Company names
     - First letters of the name. Companies of the database are renamed to
       Compañía Demo
   * - Phone / Mobile / Email / VAT
     - Ours phone / mobile / email and a fake VAT (partners of the companies of
       the database are kept)
   * - System partners
     - Partners created by the base module (OdooBot, public user, user
       templates) keep their name and contact data. The administrator is
       anonymized
   * - Bank accounts
     - Fake bank accounts, without holder name
   * - Users password
     - The same password for every user
   * - Users login
     - ``demo<id>`` (system users admin, OdooBot, public and templates are
       kept)
   * - Tokens and secrets
     - Google / Microsoft keys and tokens, API keys and 2FA secrets are removed
   * - Outgoing mail servers
     - Replaced by a fake server, pending emails are cancelled
   * - Incoming mail servers
     - Deactivated, with fake host and credentials
   * - Scheduled actions
     - Deactivated, except the ones of the base module

The result of each step is logged; a failing step is rolled back without
stopping the rest of the transformation.
