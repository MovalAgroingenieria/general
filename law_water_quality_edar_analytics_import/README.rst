.. image:: https://img.shields.io/badge/licence-AGPL--3-blue.png
   :target: http://www.gnu.org/licenses/agpl-3.0-standalone.html
   :alt: License: AGPL-3

========================================
Law Water Quality: EDAR Analytics Import
========================================

This module integrates with Odoo a tool to import EDAR water analytics directly
into Odoo from laboratory PDF reports, without manual data entry.

Description
===========

Handles the import of EDAR water analytics from laboratory PDF reports into Odoo,
streamlining data entry and management for water users associations.

Activating this app for a client
=================================

Installing this module registers the app but does **not** expose it to
this instance's regular employees yet — only Odoo administrators can
open it, to verify the URL/credentials are correct first.

To make it visible to this instance's employees:

1. **Settings > Autenticación > External Apps**, open "EDAR Analytics Import".
2. Fill in **App URL**, **Keycloak Client ID/Secret** and **App Shared
   Secret** for the analiticas-aguas-edar Keycloak client. The OIDC client is
   application-specific; the service user configured in Auth Settings is
   instance-specific (``svc-<db_name>``). **App Shared Secret** must match
   ``ANALITICAS_ODOO_SHARED_SECRET`` in the app's ``.env.docker.cpd``.
3. Check **"Enabled for client"** and save.

The app serves several Odoo instances, so this module adds ``db=<database>``
next to ``ticket=`` in the app URL. The app only accepts databases listed in
its ``config/instances.js`` and redeems the ticket against that instance's
configured URL (``<url>/moval/redeem-ticket``); the session is then locked
to that instance.

See the ``moval_external_apps_auth`` README for the full explanation of
this gating mechanism.

Credits
=======

* Moval Agroingeniería S.L.

Contributors
------------

* Juan José Bautista <jjbautista@moval.es>
* Alberto Hernández <ahernandez@moval.es>
* Miguel Mora <mmora@moval.es>
* Víctor Mora <vmora@moval.es>
* Juan Carlos Olivas <jcolivas@moval.es>
* Carlos Ramos <cramos@moval.es>
* Pablo Salguero <psalguero@moval.es>
* Juanu Sandoval <jsandoval@moval.es>
* Jorge Vera <jvera@moval.es>

Maintainer
----------

.. image:: https://raw.githubusercontent.com/MovalAgroingenieria/public-assets/master/logos/logo_moval_small.png
   :target: http://moval.es
   :alt: Moval Agroingeniería

This module is maintained by Moval Agroingeniería.
