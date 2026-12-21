# -*- coding: utf-8 -*-
# Copyright 2026 Moval Agroingeniería
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl.html).

import json
import logging
from collections import OrderedDict

from lxml import etree

from odoo import SUPERUSER_ID, api
from odoo.modules.module import get_module_resource


_logger = logging.getLogger(__name__)

MODULE = 'remotecontrol_irrimax'
RECENT_DEFAULTS = OrderedDict([
    ('window_hours', 72),
])


def _update_get_readings_code(env):
    xmlid = 'remotecontrol_irrimax_action_get_readings'
    action = env.ref('%s.%s' % (MODULE, xmlid), raise_if_not_found=False)
    if not action:
        return
    tree = etree.parse(get_module_resource(MODULE, 'data', 'data.xml'))
    node = tree.xpath('//record[@id="%s"]/field[@name="code"]' % xmlid)[0]
    action.write({'code': node.text})
    _logger.info('Updated %s code from data.xml', xmlid)


def _set_recent_connection_params(env):
    # Adds only missing keys: credentials and custom values are preserved.
    remote = env.ref('%s.remotecontrol_irrimax' % MODULE,
                     raise_if_not_found=False)
    if not remote:
        return
    try:
        params = json.loads(remote.connection_params or '{}',
                            object_pairs_hook=OrderedDict)
    except ValueError:
        params = None
    if not isinstance(params, dict) or not isinstance(
            params.get('recent', {}), dict):
        _logger.warning(
            'Irrimax connection_params not updated: unexpected JSON format')
        return
    recent = params.setdefault('recent', OrderedDict())
    missing = [key for key in RECENT_DEFAULTS if key not in recent]
    for key in missing:
        recent[key] = RECENT_DEFAULTS[key]
    if missing:
        remote.write({'connection_params': json.dumps(params, indent=4)})
        _logger.info('Added recent.%s to Irrimax connection_params',
                     ', recent.'.join(missing))


def _disable_legacy_daily_sync_cron(env):
    # The scheduled procedure is now "Get Recent Readings"; the legacy one
    # would start recovering all the history since the last reading.
    daily_sync = env.ref('%s.remotecontrol_irrimax_procedure' % MODULE,
                         raise_if_not_found=False)
    if daily_sync and daily_sync.cron_id.active:
        daily_sync.cron_id.active = False
        _logger.info('Disabled legacy Irrimax Daily Sync cron %s',
                     daily_sync.cron_id.id)


def migrate(cr, version):
    if not version:
        return
    _logger.info('remotecontrol_irrimax post-migration 10.0.1.0.2 started')
    env = api.Environment(cr, SUPERUSER_ID, {})
    _update_get_readings_code(env)
    _set_recent_connection_params(env)
    _disable_legacy_daily_sync_cron(env)
    _logger.info('remotecontrol_irrimax post-migration 10.0.1.0.2 completed')
