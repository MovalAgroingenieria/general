# -*- coding: utf-8 -*-
# 2026 Moval Agroingeniería
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).

from odoo import api, models
from odoo.addons.calendar.models.calendar import get_real_ids


class IrAttachment(models.Model):
    _inherit = 'ir.attachment'

    @api.model
    def _search(self, args, offset=0, limit=None, order=None, count=False,
                access_rights_uid=None):
        # Compare stored event IDs without expanding recurring occurrences.
        return super(IrAttachment, self.with_context(virtual_id=False))._search(
            args, offset=offset, limit=limit, order=order, count=count,
            access_rights_uid=access_rights_uid,
        )

    @api.model
    def create(self, vals):
        if (vals.get('res_model') == 'calendar.event'
                and isinstance(vals.get('res_id'), basestring)
                and vals.get('res_id')):
            vals = dict(vals, res_id=get_real_ids(vals['res_id']))
        return super(IrAttachment, self).create(vals)

    @api.model
    def default_get(self, fields_list):
        if (self._context.get('default_res_model') == 'calendar.event'
                and isinstance(self._context.get('default_res_id'), basestring)
                and self._context.get('default_res_id')):
            self = self.with_context(
                default_res_id=get_real_ids(self._context['default_res_id']),
            )
        res = super(IrAttachment, self).default_get(fields_list)
        if (res.get('res_model') == 'calendar.event'
                and isinstance(res.get('res_id'), basestring)
                and res.get('res_id')):
            res['res_id'] = get_real_ids(res['res_id'])
        return res
