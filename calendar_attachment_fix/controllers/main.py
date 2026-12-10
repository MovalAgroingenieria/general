# -*- coding: utf-8 -*-
# 2026 Moval Agroingeniería
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).

from odoo import http
from odoo.addons.calendar.models.calendar import get_real_ids
from odoo.addons.web.controllers.main import (
    Binary as WebBinary,
    serialize_exception,
)


class Binary(WebBinary):

    @http.route()
    @serialize_exception
    def upload_attachment(self, callback, model, id, ufile):
        if model == 'calendar.event' and isinstance(id, basestring) and id:
            try:
                id = str(get_real_ids(id))
            except ValueError:
                pass
        return super(Binary, self).upload_attachment(
            callback, model, id, ufile)
