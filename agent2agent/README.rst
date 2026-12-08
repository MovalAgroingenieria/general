.. |badge1| image:: https://img.shields.io/badge/licence-AGPL--3-blue.png
    :target: http://www.gnu.org/licenses/agpl-3.0-standalone.html
    :alt: License: AGPL-3

|badge1|


===========================
Agent2Agent (A2A) Reception
===========================

**Table of contents**

.. contents::
   :local:

Description
===========

Exposes an `A2A protocol <https://a2a-protocol.org/>`_ endpoint so that external AI
agents can talk to a public reception agent of your company, and lets your users
review in Odoo every task handled by that agent.

The module publishes:

* ``GET /.well-known/agent-card.json``: the Agent Card that describes the agent,
  its skill, the endpoint and the required authentication.
* ``POST /a2a``: the JSON-RPC 2.0 endpoint (A2A protocol 1.0, with backward
  compatibility for 0.3 clients), implemented with the official
  `a2a-sdk <https://github.com/a2aproject/a2a-python>`_ running inside Odoo.

The reception agent is deliberately thin: it triages, it does not do the work.

* Rules answer the obvious cases: the choice among offered options, empty
  messages, requests for private data or actions.
* Optionally, a **triage model** (any OpenAI-compatible API: OpenAI, Ollama,
  vLLM...) decides for the rest with one structured call: point to resources
  of the approved public **catalog**, **answer** with the public knowledge
  configured in Odoo, ask a **clarification**, **reject**, or **escalate** to
  a person. Without a model (or if it fails, or the consumer exceeds its
  monthly token budget) the rules answer from the catalog alone.
* URLs always come from the catalog: links written by the model that are not
  in the catalog are removed.
* An escalated task stays *working* for the remote agent. In Odoo, it carries
  the escalation context (consumer, organization, portal users, token budget,
  urgency, reason, conversation) and anyone with access answers it with *Send
  message* in the chatter: that message is the answer the remote agent gets.
* It cannot access customer data, send messages, take commercial commitments
  nor act on behalf of anybody.
* Every remote agent (consumer) needs its own API key and only sees its own
  tasks.

Tasks, their conversation, the triage decisions and their result are stored in
Odoo (*Agent2Agent > Tasks*), with an optional retention period.

Configuration
=============

Python dependencies
~~~~~~~~~~~~~~~~~~~

Install the A2A SDK in the Odoo virtual environment before installing the
module (versions tested with Odoo 16.0 and Python 3.10)::

    pip install "a2a-sdk[http-server]==1.3.0"

It also installs ``pydantic`` 2, ``httpx`` (used for the triage model) and
upgrades ``typing_extensions`` (>= 4.16).

The module depends on ``mail`` and on ``queue_job`` (`OCA/queue
<https://github.com/OCA/queue>`_): requests sent with ``returnImmediately``
are answered by a job, so the job runner must be running (``server_wide_modules
= base,web,queue_job`` and, with workers, the ``[queue_job]`` section). Jobs use
the ``root.agent2agent`` channel.

Database
~~~~~~~~

``/a2a`` and ``/.well-known/agent-card.json`` are called without an Odoo
session, so Odoo must find the database from the request alone: the instance
(or the host name, with ``dbfilter = ^%d$`` or ``^%h$``) must resolve to a
**single database**. Otherwise both routes answer ``404``.

Settings
~~~~~~~~

In *Settings > Agent2Agent* (or *Agent2Agent > Configuration > Settings*):

* **Agent Company** (only shown with multiple companies): the company the
  agent represents, whatever the company the user is working in. Its name and
  website are the provider of the card, and its **Agent Description** and
  **Agent Knowledge** are the ones edited here and used by the agent. Empty:
  the company of the public user (stored in the ``agent2agent.company_id``
  system parameter). There is one reception agent per database.
* **Agent Name** and **Agent Description**: published in the Agent Card;
  ``{company}`` is replaced by the company name. Leave them empty to use the
  defaults (``{company} Reception Agent`` and a generic description of a
  reception agent).
* The **Agent Description** is translatable: the text area edits the language
  of the current user and the language button opens the other translations.
  The card is returned in the language requested in the ``Accept-Language``
  header (English when it is missing or not installed), and is sent with
  ``Vary: Accept-Language``. The name is not translated.
* **A2A Public URL**: public base URL announced to remote agents, e.g.
  ``https://agents.example.com``. When empty, ``web.base.url`` is used; behind
  a reverse proxy set it explicitly (or freeze ``web.base.url`` with the
  ``web.base.url.freeze`` system parameter) so that the card never announces an
  internal address.
* *Open the published Agent Card* shows ``/.well-known/agent-card.json`` in a
  new window, as remote agents read it.
* **Triage Model**: base **URL** of an OpenAI-compatible API (e.g.
  ``https://api.openai.com/v1`` or ``http://ollama-host:11434``; ``/v1`` is
  added when missing), **Model** and **API Key** (sent as a Bearer token; empty
  for servers without authentication). Leave the URL empty to answer only with
  the rules. The model must support structured outputs (``response_format``
  with a JSON schema).
* **Timeout** of each model call (default 30 s; a blocking ``SendMessage``
  waits for it) and **Extra** parameters: a JSON object merged into every
  request, e.g. ``{"temperature": 0}`` or, for reasoning models served by
  Ollama, ``{"reasoning_effort": "none"}``.
* **Agent Knowledge**: public facts the model may use to answer directly
  (office hours, services, policies...). It is sent to the model provider:
  never write confidential information. Requests that neither the knowledge nor
  the catalog answer are escalated. It is not translated: the model answers in
  the language of the question.
* **A2A Task Retention (days)**: tasks without activity for longer are deleted
  by the daily *A2A: Purge old tasks* cron. ``0`` (default) keeps them forever.

The maximum request body accepted by ``/a2a`` is 64 KB; it can be changed with
the ``agent2agent.max_body_bytes`` system parameter.

ChatGPT Workspace oracle
~~~~~~~~~~~~~~~~~~~~~~~~

By default, escalations remain **Manual**. To use a published Workspace Agent,
configure **Escalation Oracle** in Settings (system administrators only):

#. Publish the agent's API channel and copy its ``agtch_...`` identifier.
#. Create a ChatGPT access token with the **Workspace Agents** scope, with
   access to that channel. This is not an OpenAI Platform API key.
#. Give the agent an email connection able to send the answer from a known
   address. Configure that exact **Oracle Sender** in Odoo.
#. Deliver a dedicated mailbox to **this database**, using Odoo's incoming mail
   server or mail gateway. The module installs the ``a2a-oracle`` alias for
   ``a2a.task``. Set **Oracle Reply Address** to the address that reaches it.
   If the mailbox local part differs, configure an alias for that local part
   targeting ``a2a.task``, or a dedicated incoming server with that model.
   Installing the alias alone does not create a mailbox or enable mail fetching.
#. Enter the channel and token, then select **ChatGPT Workspace** and save.
   Keep the provider Manual until mail delivery and the agent are ready.

The agent must be instructed to answer the supplied escalation and send one
email to the exact recipient and subject supplied by the trigger. The body
contains only the answer for the external consumer: no quoted prompt, token,
attachments or internal notes. The email action must be permitted by the
workspace's connection policy. The trigger also includes these instructions.

Odoo sends a queued request to
`the Workspace Agents trigger API
<https://learn.chatgpt.com/workspace-agents/trigger-runs>`_.
A ``202`` response means accepted, not answered; the API does not return the
agent's answer. The return path is email, so ChatGPT does not need HTTP access
to the development Odoo host. Keep the job runner active and restricted to the
intended database. Use separate mailboxes for development and production.

Each task uses an idempotency key based on its database UUID and task UUID.
Connection failures, HTTP 408/429 and server errors retry through ``queue_job``
(up to five attempts). Other HTTP failures leave an error on the task for an
administrator; the task stays open for a human answer. After exhausted
transient retries, inspect the failed job. **Send to Oracle** submits an
existing manual escalation or retries an unsent/failed dispatch after fixing
configuration. It does not resend a request already accepted by the provider.
Do not copy the database UUID between concurrently active clones.

Incoming email must carry ``[A2A-REPLY:<reply_token>]`` in its subject and match
the sender captured at dispatch. Only an escalated task still waiting for that
email can be completed. Invalid, duplicate, cross-task and late replies are
rejected; email never creates tasks. The token is removed from the stored
subject and consumed on acceptance. Attachments are discarded. The A2A result
is ``answered``, state ``completed``, with ``source: oracle``. Human replies
and internal notes retain their existing behavior.

The mailbox must enforce sender authentication (SPF/DKIM/DMARC); matching a
From address alone is not proof of origin. The task token is an additional
secret. Protect incoming mail and the Workspace access token. Escalation
context is sent to ChatGPT, including consumer identity, portal login references
and conversation. These references do not grant access to private customer data.

Consumers and API keys
~~~~~~~~~~~~~~~~~~~~~~

Each external agent is a *consumer* (*Agent2Agent > Configuration >
Consumers*, *Agent2Agent / Administrator* group):

#. Create the consumer, select the **partner** (company or person) that operates
   the agent and describe why it has access. A partner may have several
   consumers (one per agent or environment).
#. Click *Generate API Key* and hand the key securely to the operator. It is
   shown only once: Odoo stores an HMAC fingerprint, never the key.
#. *Rotate API Key* or *Revoke API Key* invalidate the current key at once.
   Archiving the consumer also blocks it.

**Monthly Token Budget** limits the model tokens a consumer can use per
calendar month (``0`` = unlimited); the form shows the tokens used this month.
Beyond the budget, only the rules answer.

The partner form shows an *A2A Consumers* smart button (for *Agent2Agent* users)
when the partner has consumers; it opens them, ready to add a new one.

Public catalog
~~~~~~~~~~~~~~

*Agent2Agent > Configuration > Public Catalog* lists the only resources the
agent may return. It starts empty; databases with demo data get generic examples
(``example.com``) to try the agent. Each resource has a stable code (returned to agents), an ``https://`` URL, a
description, the audience, the access conditions and **keywords**: comma
separated words or phrases, in any language (case and accents are ignored),
that link a question to the resource. Prefer specific phrases (``customer
portal``, ``user guide``) to generic words. Words of the company name are
ignored (they appear in most questions). The resource with code ``contact``
is offered when there is no answer or the request is out of scope.

Reverse proxy
~~~~~~~~~~~~~

Remote agents must reach Odoo through HTTPS: the API key travels in a header.

Odoo configuration file::

    proxy_mode = True

With ``proxy_mode`` Odoo trusts ``X-Forwarded-For``, ``X-Forwarded-Proto`` and
``X-Forwarded-Host``, so logs show the real client address and generated URLs
use the public scheme and host. Odoo 16 applies them **only when
``X-Forwarded-Host`` is present**. The proxy must:

* Forward ``Host`` and set the ``X-Forwarded-*`` headers (and overwrite any
  value sent by the client).
* Pass the request headers ``X-API-Key``, ``A2A-Version``, ``Content-Type`` and
  ``A2A-Extensions`` unchanged. Do not log ``X-API-Key`` (the default access log
  formats do not).
* Route **exactly** these paths to Odoo:

  * ``/.well-known/agent-card.json`` (``GET``). The Agent Card must be served
    from the root of the host announced in *A2A Public URL*. Many proxies or
    web servers handle ``/.well-known/`` themselves (e.g. ACME challenges): add
    a specific location for this file.
  * ``/a2a`` (``POST``).
  * ``/agent2agent/static/`` (``GET``, icon of the card).

* Accept bodies up to ``agent2agent.max_body_bytes`` (64 KB by default) and keep
  the read timeout above the time needed to answer (a few seconds).
* Optionally limit the request rate per client address.

If the main domain (e.g. ``example.com``) is served by another server, either
publish the agent on a sub-domain pointing to Odoo (recommended, e.g.
``agents.example.com``) or make that server proxy
``/.well-known/agent-card.json`` and ``/a2a`` to Odoo; in both cases set *A2A
Public URL* to the public host.

nginx
^^^^^

Example of a dedicated nginx virtual host that only exposes the A2A routes::

    limit_req_zone $binary_remote_addr zone=a2a:10m rate=30r/m;

    upstream odoo16 {
        server 127.0.0.1:8069;  # Odoo HTTP port
    }

    server {
        listen 443 ssl http2;
        server_name agents.example.com;
        ssl_certificate     /etc/ssl/certs/agents.example.com.pem;
        ssl_certificate_key /etc/ssl/private/agents.example.com.key;

        proxy_set_header Host              $host;
        proxy_set_header X-Forwarded-Host  $host;
        proxy_set_header X-Forwarded-For   $remote_addr;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_set_header X-Real-IP         $remote_addr;

        location = /.well-known/agent-card.json {
            limit_except GET { deny all; }
            proxy_pass http://odoo16;
        }

        location = /a2a {
            limit_except POST { deny all; }
            limit_req zone=a2a burst=10 nodelay;
            client_max_body_size 64k;
            proxy_read_timeout 60s;
            proxy_pass http://odoo16;
        }

        location /agent2agent/static/ {
            limit_except GET { deny all; }
            proxy_pass http://odoo16;
        }

        # Nothing else of Odoo (web client, database manager...) is published.
        location / {
            return 404;
        }
    }

    server {
        listen 80;
        server_name agents.example.com;
        return 301 https://$host$request_uri;
    }

When the routes are added to an existing Odoo virtual host instead, add only the
three ``location`` blocks above; the rest of that host keeps its configuration.

Apache 2.4
^^^^^^^^^^

Required modules (Debian/Ubuntu)::

    a2enmod proxy proxy_http headers ssl

Example of a dedicated Apache virtual host that only exposes the A2A routes::

    <VirtualHost *:443>
        ServerName agents.example.com

        SSLEngine on
        SSLCertificateFile    /etc/ssl/certs/agents.example.com.pem
        SSLCertificateKeyFile /etc/ssl/private/agents.example.com.key

        # Forward Host and set the X-Forwarded-* headers. Apache would append
        # them to the values sent by the client: disable that and set them.
        ProxyPreserveHost On
        ProxyAddHeaders Off
        RequestHeader set X-Forwarded-Host  "expr=%{HTTP_HOST}"
        RequestHeader set X-Forwarded-For   "expr=%{REMOTE_ADDR}"
        RequestHeader set X-Forwarded-Proto "https"
        RequestHeader set X-Real-IP         "expr=%{REMOTE_ADDR}"
        ProxyTimeout 60

        # Only these paths reach Odoo (port 8069); the original path is appended.
        ProxyPassMatch "^/\.well-known/agent-card\.json$" "http://127.0.0.1:8069"
        ProxyPassMatch "^/a2a$"                           "http://127.0.0.1:8069"
        ProxyPassMatch "^/agent2agent/static/"            "http://127.0.0.1:8069"

        # Nothing else of Odoo (web client, database manager...) is published.
        <Location "/">
            Require all denied
        </Location>
        <LocationMatch "^/(\.well-known/agent-card\.json$|agent2agent/static/)">
            Require method GET HEAD
        </LocationMatch>
        <LocationMatch "^/a2a$">
            Require method POST
        </LocationMatch>
    </VirtualHost>

    <VirtualHost *:80>
        ServerName agents.example.com
        Redirect permanent / https://agents.example.com/
    </VirtualHost>

Notes:

* Request headers (``X-API-Key``, ``A2A-Version``...) are passed unchanged by
  default. The standard ``common`` and ``combined`` log formats do not record
  ``X-API-Key``; do not add ``%{X-API-Key}i`` to custom formats.
* Other paths answer ``403``.
* Body size: Odoo rejects bodies above ``agent2agent.max_body_bytes`` with
  ``413``. Apache 2.4.52 (Ubuntu 22.04) does not apply ``LimitRequestBody`` to
  proxied requests, so it is not used here.
* If another proxy or load balancer sits in front of Apache, ``REMOTE_ADDR`` is
  its address: restore the client address with ``mod_remoteip`` first.
* Apache has no built-in per-client request rate limit; use a module such as
  ``mod_evasive`` or ``mod_qos``, or the firewall, if needed.

When Odoo is already published by an Apache virtual host (``ProxyPass /
http://127.0.0.1:8069/``), ``/a2a`` already reaches Odoo. In that host:

* Set the same ``ProxyPreserveHost``, ``ProxyAddHeaders`` and ``RequestHeader``
  lines.
* ``ProxyPass`` rules are evaluated in order and the first match wins. If
  ``/.well-known/`` is excluded (e.g. ``ProxyPass "/.well-known/" "!"`` for
  Let's Encrypt), add before that line::

      ProxyPassMatch "^/\.well-known/agent-card\.json$" "http://127.0.0.1:8069"

Checking the setup
^^^^^^^^^^^^^^^^^^

Check the setup from outside::

    curl -s https://agents.example.com/.well-known/agent-card.json
    curl -s https://agents.example.com/a2a \
        -H "Content-Type: application/json" -H "A2A-Version: 1.0" \
        -H "X-API-Key: $A2A_KEY" \
        -d '{"jsonrpc": "2.0", "id": 1, "method": "SendMessage", "params":
            {"message": {"messageId": "1", "role": "ROLE_USER",
            "parts": [{"text": "How can I contact you?"}]}}}'

The ``url`` of the card must be ``https://agents.example.com/a2a``, and the
second call must return a task in ``TASK_STATE_COMPLETED`` (``401`` means a
wrong or missing key, ``404`` a database selection problem).

Usage
=====

Odoo users
~~~~~~~~~~

*Agent2Agent > Tasks* lists the tasks of all consumers (group *Agent2Agent /
User*): the remote agent, the first question, the result returned
(*Answered*, *Clarification Required*, *Not Found*, *Unsupported*,
*Escalated*, *Error*), the A2A state and, optionally, the route, urgency and
model tokens. The form shows the conversation, the triage data (route, model,
latency, tokens) and, for escalated tasks, the *Escalation* tab with the
context as JSON; structured data and the raw task are available in debug mode.
Filters show tasks waiting for us (*working*), escalated ones, tasks waiting for
the remote agent, failed ones and those that could not be answered, which hint
at resources missing from the catalog.

The chatter logs every turn as a note by OdooBot (question, route, reason,
model usage, answer) and tracks the state and the result. On a task waiting
for an answer (*working* or *input required*):

* **Send message** answers the remote agent: the task becomes *completed* with
  the text of the message (result ``answered``, ``"source": "human"``). Reload
  the form to see the new state.
* **Log note** stays internal.

Once the task is closed, *Send message* is refused; use *Log note*. Followers
are only internal users: nothing is emailed to the remote agent.

Remote agents
~~~~~~~~~~~~~

#. Read the Agent Card at ``https://<host>/.well-known/agent-card.json``.
#. Call ``POST https://<host>/a2a`` (JSON-RPC 2.0) with the headers
   ``Content-Type: application/json``, ``X-API-Key: <key>`` and, for A2A 1.0
   methods, ``A2A-Version: 1.0`` (without it the request is processed as A2A
   0.3, as the specification requires).
#. Supported methods: ``SendMessage``, ``GetTask``, ``ListTasks`` and
   ``CancelTask`` (A2A 1.0); ``message/send``, ``tasks/get`` and
   ``tasks/cancel`` (A2A 0.3). Streaming, push notifications and the extended
   card are not supported and return the corresponding A2A error.
#. Send the question as a text part (or as ``{"question": "..."}`` in a data
   part). Every answer contains a short text part and a data part with this
   structure (schema ``agent2agent.reception/v1``):

   .. code-block:: json

       {
         "schema": "agent2agent.reception/v1",
         "result": "answered",
         "summary": "Official resources for your request:",
         "resources": [
           {"id": "contact", "name": "Contact", "description": "...",
            "url": "https://www.example.com/contact", "audience": "public",
            "access": "Public"}
         ],
         "nextSteps": [{"action": "visit_resource", "resourceId": "contact"}],
         "limits": ["Only approved public information is provided.",
                    "..."]
       }

   ============================ ================== ==============================
   ``result``                   A2A task state     Next step
   ============================ ================== ==============================
   ``answered``                 completed          ``visit_resource``
   ``clarification_required``   input-required     ``reply_clarification``
   ``not_found``                completed          ``contact_human``
   ``unsupported``              rejected           ``contact_human``
   ``escalated``                working            ``poll_task``
   ``pending``                  working            ``poll_task``
   ``error``                    failed             retry later
   ============================ ================== ==============================

   ``source`` is ``agent`` for automatic answers and ``human`` for answers
   written by a person.

#. ``escalated`` and ``pending`` (answer being prepared, e.g. after
   ``"configuration": {"returnImmediately": true}``) keep the task *working*:
   poll it with ``GetTask`` until it leaves that state. Messages sent to a
   *working* task are added to it and answered with ``pending``.

#. When the result is ``clarification_required`` the data part also lists
   ``options`` (``id`` and ``name``). Reply in the same task (same ``taskId``
   and ``contextId``) with the ``id`` of an option, as text or as
   ``{"resourceId": "<id>"}`` in a data part. Questions asked by the triage
   model may come without options: answer them with text. After two
   clarifications the agent no longer asks (it answers or escalates). The
   ``contextId`` may be omitted when the ``taskId`` is given.

Known issues / Roadmap
======================

* Escalated tasks are answered by people in the chatter. Next: an "oracle"
  (e.g. a ChatGPT workspace agent) triggered with the escalation context that
  answers by email to an Odoo alias, routed to the task with a per-task reply
  token.
* Per-consumer rate limits, automated tests and translations are pending.
* After *Send message* the form does not reload by itself (Odoo 16 only reloads
  when the message has recipients).
* Streaming (``SendStreamingMessage``) and push notifications are not supported.
* Run the `A2A conformance kit <https://github.com/a2aproject/a2a-tck>`_ against a
  deployed instance.

Credits
=======

Authors
~~~~~~~

* Moval Agroingeniería S.L.

Contributors
~~~~~~~~~~~~

* Juanu Sandoval <jsandoval@moval.es>

Maintainers
~~~~~~~~~~~

This module is maintained by Moval Agroingeniería.

.. image:: https://raw.githubusercontent.com/MovalAgroingenieria/public-assets/master/logos/logo_moval_small.png
   :alt: Moval Agroingeniería
   :target: http://moval.es
