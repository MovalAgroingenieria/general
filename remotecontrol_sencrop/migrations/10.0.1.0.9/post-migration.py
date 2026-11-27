# -*- coding: utf-8 -*-
# Copyright 2026 Moval Agroingeniería
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl.html).

import logging

from lxml import etree

from odoo import api, SUPERUSER_ID
from odoo.modules.module import get_module_resource


_logger = logging.getLogger(__name__)

MODULE = 'remotecontrol_sencrop'


def migrate(cr, version):
    if not version:
        return
    env = api.Environment(cr, SUPERUSER_ID, {})
    xmlid = 'remotecontrol_sencrop_action_get_recent_readings'
    action = env.ref('%s.%s' % (MODULE, xmlid), raise_if_not_found=False)
    if not action:
        return
    tree = etree.parse(
        get_module_resource(MODULE, 'data', 'recent_readings_data.xml'))
    node = tree.xpath('//record[@id="%s"]/field[@name="code"]' % xmlid)[0]
    action.write({'code': node.text})
    _logger.info('Updated %s code from recent_readings_data.xml', xmlid)
