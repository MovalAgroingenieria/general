# -*- coding: utf-8 -*-
# 2026 Moval Agroingeniería
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).

import base64
import io
import json
import re

from mock import patch
from werkzeug.datastructures import FileStorage
from werkzeug.test import EnvironBuilder

from odoo import SUPERUSER_ID
from odoo.addons.calendar_attachment_fix.controllers.main import Binary
from odoo.tests.common import TransactionCase


class TestCalendarAttachmentFix(TransactionCase):
    """Tests for calendar_attachment_fix module."""

    def setUp(self):
        super(TestCalendarAttachmentFix, self).setUp()
        group_user = self.env.ref('base.group_user')
        user = self.env['res.users'].search([
            ('id', '!=', SUPERUSER_ID),
            ('groups_id', 'in', group_user.id),
        ], limit=1)
        if not user:
            user = self.env['res.users'].with_context(
                no_reset_password=True,
            ).create({
                'name': 'Calendar Test User',
                'login': 'calendar_attach_test_user',
                'email': 'calendar_attach_test@example.com',
                'groups_id': [(6, 0, [group_user.id])],
            })
        self.test_user = user

    def _create_event(self, recurring=False):
        vals = {
            'name': 'Test Event (rec: %s)' % recurring,
            'start': '2026-12-15 07:00:00',
            'stop': '2026-12-15 08:00:00',
        }
        if recurring:
            vals.update({
                'recurrency': True,
                'rrule_type': 'daily',
                'interval': 1,
                'count': 5,
                'end_type': 'count',
            })
        return self.env['calendar.event'].sudo(self.test_user.id).create(vals)

    def _make_attachment(self, res_model, res_id):
        data = base64.b64encode(b'test content')
        return self.env['ir.attachment'].sudo(self.test_user.id).create({
            'name': 'test_file.txt',
            'datas': data,
            'datas_fname': 'test_file.txt',
            'res_model': res_model,
            'res_id': res_id,
        })

    def _upload_attachment(self, model, res_id, filename='upload.txt'):
        file_storage = FileStorage(
            stream=io.BytesIO(b'upload content'),
            filename=filename,
            content_type='text/plain',
        )
        environ = EnvironBuilder(
            method='POST', path='/web/binary/upload_attachment',
        ).get_environ()
        controller = Binary()
        with patch('odoo.http.request') as mock_req, patch(
            'odoo.addons.web.controllers.main.request', mock_req
        ):
            mock_req.env = self.env(user=self.test_user.id)
            mock_req.httprequest.environ = environ
            mock_req.httprequest.user_agent.browser = 'chrome'
            result = controller.upload_attachment(
                'test_callback', model, res_id, file_storage)
        body = result.data if hasattr(result, 'data') else result
        match = re.search(r'\("test_callback",\s*(\{.*\})\)', body)
        self.assertIsNotNone(match)
        return json.loads(match.group(1))

    def test_01_create_orm_non_recurring(self):
        event = self._create_event(recurring=False)
        attachment = self._make_attachment('calendar.event', event.id)
        self.assertEqual(attachment.res_id, event.id)

    def test_02_create_orm_recurring_event(self):
        event = self._create_event(recurring=True)
        virtual_id = '%s-20261215070000' % event.id
        attachment = self._make_attachment('calendar.event', virtual_id)
        self.assertEqual(attachment.res_id, event.id)

    def test_03_create_orm_recurring_unicode(self):
        event = self._create_event(recurring=True)
        virtual_id = u'%s-20311215070000' % event.id
        attachment = self._make_attachment('calendar.event', virtual_id)
        self.assertEqual(attachment.res_id, event.id)

    def test_04_create_orm_other_model(self):
        partner = self.test_user.partner_id
        attachment = self._make_attachment('res.partner', partner.id)
        self.assertEqual(attachment.res_id, partner.id)

    def test_05_create_orm_invalid_virtual_id(self):
        with self.assertRaises(ValueError):
            self._make_attachment(
                'calendar.event', 'not-a-real-id-20261215070000')

    def test_06_default_get_non_recurring(self):
        event = self._create_event(recurring=False)
        result = self.env['ir.attachment'].with_context(
            default_res_model='calendar.event',
            default_res_id=event.id,
        ).default_get(['res_model', 'res_id'])
        self.assertEqual(result.get('res_id'), event.id)

    def test_07_default_get_recurring_event(self):
        event = self._create_event(recurring=True)
        virtual_id = '%s-20311215070000' % event.id
        result = self.env['ir.attachment'].with_context(
            default_res_model='calendar.event',
            default_res_id=virtual_id,
        ).default_get(['res_model', 'res_id'])
        self.assertEqual(result.get('res_id'), event.id)

    def test_08_default_get_other_model(self):
        partner = self.test_user.partner_id
        result = self.env['ir.attachment'].with_context(
            default_res_model='res.partner',
            default_res_id=partner.id,
        ).default_get(['res_model', 'res_id'])
        self.assertEqual(result.get('res_id'), partner.id)

    def test_09_upload_recurring_event(self):
        event = self._create_event(recurring=True)
        virtual_id = u'%s-20261215070000' % event.id
        payload = self._upload_attachment('calendar.event', virtual_id)
        self.assertNotIn('error', payload)
        self.assertIn('id', payload)
        attachment = self.env['ir.attachment'].browse(payload['id'])
        self.assertEqual(attachment.res_id, event.id)

    def test_10_upload_non_recurring_event(self):
        event = self._create_event(recurring=False)
        payload = self._upload_attachment('calendar.event', str(event.id))
        self.assertNotIn('error', payload)
        self.assertIn('id', payload)
        attachment = self.env['ir.attachment'].browse(payload['id'])
        self.assertEqual(attachment.res_id, event.id)
