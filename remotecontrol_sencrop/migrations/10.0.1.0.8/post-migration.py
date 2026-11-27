# -*- coding: utf-8 -*-
# Copyright 2026 Moval Agroingeniería
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl.html).

import logging

from lxml import etree

from odoo import api, SUPERUSER_ID
from odoo.modules.module import get_module_resource


_logger = logging.getLogger(__name__)

MODULE = 'remotecontrol_sencrop'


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


def _set_hourly_schedule(env):
    # Only the shipped 30-minute default changes; custom schedules are kept.
    procedure = env.ref(
        '%s.remotecontrol_sencrop_procedure_recent' % MODULE,
        raise_if_not_found=False)
    if not procedure:
        return
    hourly = {'interval_number': 1, 'interval_type': 'hours'}
    for record in (procedure, procedure.cron_id):
        if (record and record.interval_number == 30 and
                record.interval_type == 'minutes'):
            record.write(hourly)
            _logger.info('%s %s scheduled hourly', record._name, record.id)


def migrate(cr, version):
    if not version:
        return
    env = api.Environment(cr, SUPERUSER_ID, {})
    _update_recent_action_code(env)
    _set_hourly_schedule(env)
