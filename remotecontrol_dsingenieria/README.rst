.. image:: https://img.shields.io/badge/licence-AGPL--3-blue.svg
   :target: https://www.gnu.org/licenses/agpl-3.0-standalone.html
   :alt: License: AGPL-3

============================
RemoteControl: DS Ingenieria
============================

Odoo 10 addon using only base_remotecontrol (NO custom models).
All executable actions live as Python snippets in ``data/data.xml``.

Procedures
==========

* ``DS Ingenieria: Get Recent Readings``: a single 30-minute cron that
  fetches reservoir and counter readings (two HTTP queries). Off by default.
* ``DS Ingenieria: Daily Sync``: historical recovery, cron disabled by default.
  Counter recovery uses windows up to 30 days; reservoir historical API has
  only ``desde`` so its response may be large.
* ``DS Ingenieria: Get Elements``: manual procedure, no cron. It discovers
  identifiers in recent readings and attaches a semicolon-separated UTF-8
  configuration CSV to the remote control. This is NOT a full provider catalog.

Connection
==========

``base_url``: ``https://2i.dsingenieriast.com``

``connection_params``: ``{"token":"<configure in Odoo>",
"timezone":"Europe/Madrid"}``

Optional keys: ``recent_lookback_days`` (1..7; default 2),
``recent_hasta_offset_days`` (0..1; default 0),
``history_chunk_days`` (1..30; default 30),
``elements_lookback_days`` (1..30; default 7),
``request_timeout_seconds`` (5..120; default 45),
``max_api_rows`` (1..200000; default 100000).

API endpoints documented by DS Ingenieria
========================================

* Reservoir: GET ``/api/v1/historicos?tipo=variables&variable=NivelBalsa&desde=YYYY-MM-DD``
* Counters: GET ``/api/v1/historicos?desde=YYYY-MM-DD&hasta=YYYY-MM-DD``
* Both require ``Authorization: Bearer <token>`` header.
* 35s throttle is provisional from previous module behavior; confirm quota.
* The response structure and date semantics are NOT confirmed by provider.
  This importer expects a list or ``{"data": [rows...]}`` with
  ``fecha``, ``valor`` / ``incremento_m3`` and source IDs.

Odoo configuration
==================

Device ``remotecontrol_params``: reservoir
``{"device_type":"reservoir", "dispositivo_id":"ID"}`` or counter
``{"device_type":"flowmeter", "dispositivo_id":"ID", "contador_id_interno":"COUNTER"}``.

Sensor ``remotecontrol_params``: ``{"variable":"NivelBalsa"}``,
``{"variable":"valor"}`` or ``{"variable":"incremento_m3"}``.

Operational notes
=================

* Only ``Get Elements`` attaches a CSV when manually run.
* Import actions do not create JSON attachments. A compact, safe JSON audit
  is placed in the ``bag`` only on an explicit ``Test Run``. The default
  base_remotecontrol test UI truncates long bag values.
* No token is stored in the shared ``bag`` or audit.
* A savepoint per batch protects already imported sensors when another fails.
* Historical checkpoints advance only after a successful interval.
* Do not enable the recent cron until the two API responses and inclusive/
  exclusive behavior of ``hasta`` have been verified with Postman.
* The 35s inter-request pause means even the recent cron may run longer than
  35s plus network time. Verify Odoo's actual cron timeout in the test DB.

First installation
==================

For a first installation no post-migration is needed.
Odoo loads the actions, procedures, steps and disabled crons
directly from ``data/data.xml`` (``noupdate=1``).
Install on a restored test database, configure connection
parameters and verify real API responses with Test Run.
Only enable the recent cron after validating the API.
