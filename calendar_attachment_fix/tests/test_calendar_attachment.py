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

from odoo.addons.calendar_attachment_fix.controllers.main import Binary
from odoo.exceptions import AccessError
from odoo.tests.common import TransactionCase


class TestCalendarAttachmentFix(TransactionCase):
    """Tests for calendar_attachment_fix module."""

    def setUp(self):
        super(TestCalendarAttachmentFix, self).setUp()
        self.test_user = self._create_internal_user('calendar_attach_test_user')

    def _create_internal_user(self, login):
        group_user = self.env.ref('base.group_user')
        return self.env['res.users'].with_context(
            no_reset_password=True,
        ).create({
            'name': login,
            'login': login,
            'email': '%s@example.com' % login,
            'groups_id': [(6, 0, [group_user.id])],
        })

    def _create_event(self, recurring=False, privacy='public'):
        vals = {
            'name': 'Test Event (rec: %s)' % recurring,
            'start': '2026-12-15 07:00:00',
            'stop': '2026-12-15 08:00:00',
            'privacy': privacy,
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
        group_partner_manager = self.env.ref('base.group_partner_manager')
        self.test_user.write({'groups_id': [(4, group_partner_manager.id)]})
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

    def test_11_list_recurring_attachments_as_internal_user(self):
        event = self._create_event(recurring=True)
        first_occurrence = '%s-20261215070000' % event.id
        second_occurrence = '%s-20261216070000' % event.id
        attachment = self._make_attachment('calendar.event', first_occurrence)
        payload = self._upload_attachment('calendar.event', second_occurrence)
        self.assertIn('id', payload)
        attachment_model = self.env['ir.attachment'].sudo(self.test_user.id)
        rows = attachment_model.search_read([
            ('res_model', '=', 'calendar.event'),
            ('res_id', '=', second_occurrence),
            ('type', 'in', ['binary', 'url']),
        ], ['id'])
        self.assertItemsEqual(
            [row['id'] for row in rows], [attachment.id, payload['id']],
        )

    def test_12_private_recurring_attachment(self):
        event = self._create_event(recurring=True, privacy='private')
        occurrence = '%s-20261216070000' % event.id
        attachment = self._make_attachment('calendar.event', occurrence)
        self._assert_private_attachment_access(event, occurrence, attachment)

    def test_13_private_single_event_attachment(self):
        event = self._create_event(privacy='private')
        attachment = self._make_attachment('calendar.event', event.id)
        attachment.write({'public': True})
        self._assert_private_attachment_access(event, event.id, attachment)

    def _assert_private_attachment_access(self, event, occurrence, attachment):
        outsider = self._create_internal_user('calendar_attach_outsider')
        domain = [
            ('res_model', '=', 'calendar.event'),
            ('res_id', '=', occurrence),
        ]
        owner_model = self.env['ir.attachment'].sudo(self.test_user.id)
        outsider_model = self.env['ir.attachment'].sudo(outsider.id)
        self.assertIn(attachment.id, owner_model.search(domain).ids)
        self.assertFalse(outsider_model.search(domain))
        with self.assertRaises(AccessError):
            outsider_model.browse(attachment.id).read(['datas'])
        event.with_context(tracking_disable=True, dont_notify=True).write({
            'partner_ids': [(4, outsider.partner_id.id)],
        })
        self.assertIn(attachment.id, outsider_model.search(domain).ids)
        self.assertTrue(outsider_model.browse(attachment.id).read(['datas']))
