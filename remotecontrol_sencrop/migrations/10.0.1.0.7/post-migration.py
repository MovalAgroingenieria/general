# -*- coding: utf-8 -*-
# Copyright 2026 Moval Agroingeniería
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl.html).

import json
import logging
from collections import OrderedDict

from lxml import etree

from odoo import api, SUPERUSER_ID
from odoo.modules.module import get_module_resource


_logger = logging.getLogger(__name__)

MODULE = 'remotecontrol_sencrop'
RECENT_DEFAULTS = OrderedDict([
    ('page_size', 100),
    ('window_hours', 16),
])


def _update_recent_action_code(env):
    xmlid = 'remotecontrol_sencrop_action_get_recent_readings'
    action = env.ref('%s.%s' % (MODULE, xmlid), raise_if_not_found=False)
    if not action:
        return
    tree = etree.parse(
        get_module_resource(MODULE, 'data', 'recent_readings_data.xml'))
    node = tree.xpath('//record[@id="%s"]/field[@name="code"]' % xmlid)[0]
    action.write({'code': node.text})
    _logger.info('Updated %s code from recent_readings_data.xml', xmlid)


def _set_recent_connection_params(env):
    # Adds only missing keys: credentials and custom values are preserved.
    remote = env.ref('%s.remotecontrol_sencrop' % MODULE,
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
            'SENCROP connection_params not updated: unexpected JSON format')
        return
    recent = params.setdefault('recent', OrderedDict())
    missing = [key for key in RECENT_DEFAULTS if key not in recent]
    for key in missing:
        recent[key] = RECENT_DEFAULTS[key]
    if missing:
        remote.write({'connection_params': json.dumps(params, indent=4)})
        _logger.info('Added recent.%s to SENCROP connection_params',
                     ', recent.'.join(missing))


def migrate(cr, version):
    if not version:
        return
    env = api.Environment(cr, SUPERUSER_ID, {})
    _update_recent_action_code(env)
    _set_recent_connection_params(env)
