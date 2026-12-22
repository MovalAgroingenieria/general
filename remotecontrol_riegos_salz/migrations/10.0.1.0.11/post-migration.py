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

MODULE = 'remotecontrol_riegos_salz'
REMOTE_XMLID = 'remotecontrol_riegos_salz'
PASSWORD_HASH = (
    'fbe14f7a42c7e849dd7f683f606e5ac82ef165b4c30cfbc1cdcb7e79107d98a5')
SHIPPED_ACTIONS = (
    'remotecontrol_riegos_salz_action_get_devices',
    'remotecontrol_riegos_salz_action_get_readings',
    'remotecontrol_riegos_salz_action_import_elements',
)
UPDATED_ACTIONS = (
    'remotecontrol_riegos_salz_action_get_readings',
    'remotecontrol_riegos_salz_action_import_elements',
)


def _update_from_data_xml(env, remote):
    # The records are noupdate=1: code and help are refreshed explicitly.
    tree = etree.parse(get_module_resource(MODULE, 'data', 'data.xml'))
    for xmlid in UPDATED_ACTIONS:
        action = env.ref('%s.%s' % (MODULE, xmlid),
                         raise_if_not_found=False)
        if not action:
            continue
        node = tree.xpath('//record[@id="%s"]/field[@name="code"]' % xmlid)[0]
        action.write({'code': node.text})
        _logger.info('Updated %s code from data.xml', xmlid)
    node = tree.xpath('//record[@id="%s"]/field[@name="remotecontrol_help"]'
                      % REMOTE_XMLID)[0]
    remote.write({'remotecontrol_help': node.text})
    _logger.info('Updated Riegos Salz remotecontrol help from data.xml')


def _set_password_hash(remote):
    # Credentials: only the password is forced, the rest of keys are kept.
    try:
        params = json.loads(remote.connection_params or '{}',
                            object_pairs_hook=OrderedDict)
    except ValueError:
        params = None
    if not isinstance(params, dict):
        _logger.warning(
            'Riegos Salz connection_params not updated: unexpected JSON '
            'format')
        return
    if params.get('password') == PASSWORD_HASH:
        _logger.info('Riegos Salz password already is the expected hash')
        return
    params['password'] = PASSWORD_HASH
    remote.write({'connection_params': json.dumps(params, indent=2)})
    _logger.info('Riegos Salz connection_params: password set to the hash')


def _warn_custom_actions_with_md5(env, remote):
    # Custom actions are not touched, but they would hash the hash again.
    shipped = env['remotecontrol.action']
    for xmlid in SHIPPED_ACTIONS:
        shipped |= env.ref('%s.%s' % (MODULE, xmlid),
                           raise_if_not_found=False) or shipped.browse()
    custom_actions = env['remotecontrol.action'].with_context(
        active_test=False).search([
            ('remote_id', '=', remote.id),
            ('id', 'not in', shipped.ids),
            ('code', 'ilike', 'md5('),
        ])
    for action in custom_actions:
        _logger.warning(
            "remotecontrol_riegos_salz 10.0.1.0.11: custom action %s '%s' "
            "still computes md5() of the password. The password is now the "
            "hash provided by Riegos Salz: edit the action to send it as is.",
            action.id, action.name)


def migrate(cr, version):
    if not version:
        return
    _logger.info(
        'remotecontrol_riegos_salz post-migration 10.0.1.0.11 started')
    env = api.Environment(cr, SUPERUSER_ID, {})
    remote = env.ref('%s.%s' % (MODULE, REMOTE_XMLID),
                     raise_if_not_found=False)
    if remote:
        _update_from_data_xml(env, remote)
        _set_password_hash(remote)
        _warn_custom_actions_with_md5(env, remote)
    _logger.info(
        'remotecontrol_riegos_salz post-migration 10.0.1.0.11 completed')
