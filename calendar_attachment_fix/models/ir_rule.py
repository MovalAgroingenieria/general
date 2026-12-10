# -*- coding: utf-8 -*-
# 2026 Moval Agroingeniería
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).

from odoo import SUPERUSER_ID, api, models


class IrRule(models.Model):
    _inherit = 'ir.rule'

    @api.model
    def domain_get(self, model_name, mode='read'):
        clauses, params, tables = super(IrRule, self).domain_get(
            model_name, mode,
        )
        if (model_name == 'ir.attachment' and mode == 'read'
                and self._uid != SUPERUSER_ID):
            # res_id is polymorphic, so the calendar link needs a subquery.
            clauses = clauses + ["""
                ("ir_attachment".res_model IS DISTINCT FROM %s OR NOT EXISTS (
                    SELECT 1
                      FROM calendar_event AS event
                     WHERE event.id = "ir_attachment".res_id
                       AND event.privacy = %s
                       AND event.user_id IS DISTINCT FROM %s
                       AND NOT EXISTS (
                           SELECT 1
                             FROM calendar_event_res_partner_rel AS attendee
                            WHERE attendee.calendar_event_id = event.id
                              AND attendee.res_partner_id = %s
                       )
                ))
            """]
            params = params + [
                'calendar.event', 'private', self._uid,
                self.env.user.partner_id.id,
            ]
        return clauses, params, tables
