# -*- coding: utf-8 -*-
# Copyright 2026 Moval Agroingeniería
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl.html).

import logging

from odoo import api, SUPERUSER_ID


_logger = logging.getLogger(__name__)


def migrate(cr, version):
    if not version:
        return
    env = api.Environment(cr, SUPERUSER_ID, {})
    daily_sync = env.ref(
        'remotecontrol_sencrop.remotecontrol_sencrop_procedure',
        raise_if_not_found=False)
    if daily_sync and daily_sync.cron_id.active:
        daily_sync.cron_id.active = False
        _logger.info('Disabled legacy SENCROP Daily Sync cron %s',
                     daily_sync.cron_id.id)
