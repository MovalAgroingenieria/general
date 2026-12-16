# -*- coding: utf-8 -*-
# Copyright 2026 Moval Agroingeniería
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl.html).

from datetime import datetime, timedelta
from xml.etree import ElementTree

from odoo.exceptions import ValidationError
from odoo.tests import common


class TestCheckpoint36CronAndMassSync(common.TransactionCase):
    """Validate batch cron sync, selected folders action, and tree order."""

    def _isolate_existing_confirmed_connections(self):
        """Temporarily pause pre-existing confirmed connections in tx."""
        existing = self.env['external.document.connection'].search([
            ('state', '=', 'confirmed'),
        ])
        if existing:
            existing.write({'state': 'draft'})

    def _make_conn(self, state='confirmed', name='C36 Conn'):
        return self.env['external.document.connection'].create({
            'name': name,
            'auth_method': 'badger',
            'state': state,
            'shared_link': 'https://onedrive.live.com/?id=root123',
            'drive_id': '949121E43D952CCB',
            'root_folder_id': '949121E43D952CCB!93072',
            'root_path': 'SOCIOS',
            'badger_token': 'c36-token',
            'badger_token_expires_at': (
                datetime.utcnow() + timedelta(hours=1)
            ).strftime('%Y-%m-%d %H:%M:%S'),
        })

    def _make_folder(self, conn, origin_code, partner_name,
                     last_check_date=False):
        partner = self.env['res.partner'].create({'name': partner_name})
        return self.env['external.document.folder'].create({
            'connection_id': conn.id,
            'origin_code': origin_code,
            'external_drive_id': conn.drive_id,
            'external_item_id': 'item-%s' % origin_code,
            'res_model': 'res.partner',
            'res_id': partner.id,
            'last_check_date': last_check_date,
            'state': 'active',
        })

    def test_01_tree_view_res_name_first_and_default_order(self):
        """Folder tree puts res_name first and sets default_order."""
        view = self.env.ref(
            'moval_external_documents.view_ext_doc_folder_tree'
        )
        root = ElementTree.fromstring(view.arch)
        self.assertEqual(root.attrib.get('default_order'),
                         'res_name, origin_code')
        fields_order = [
            node.attrib.get('name')
            for node in root.findall('field')
        ]
        self.assertGreaterEqual(len(fields_order), 4)
        self.assertEqual(fields_order[0], 'res_name')
        self.assertEqual(fields_order[1], 'res_record_state')
        self.assertIn('origin_code', fields_order)
        self.assertEqual(
            self.env['external.document.folder']._order,
            'res_name, origin_code',
        )

    def test_02_cron_priority_batch_limit_and_confirmed_only(self):
        """Cron prioritizes last_check_date=False, respects batch_size."""
        self._isolate_existing_confirmed_connections()
        conn_ok = self._make_conn(state='confirmed', name='C36 Confirmed')
        conn_draft = self._make_conn(state='draft', name='C36 Draft')

        now = datetime.utcnow()
        older = (now - timedelta(days=5)).strftime('%Y-%m-%d %H:%M:%S')
        newer = (now - timedelta(days=1)).strftime('%Y-%m-%d %H:%M:%S')

        f_draft = self._make_folder(conn_draft, 'SocioDraft', 'Partner D')
        f_newer = self._make_folder(
            conn_ok, 'SocioNewer', 'Partner B', last_check_date=newer,
        )
        f_older = self._make_folder(
            conn_ok, 'SocioOlder', 'Partner A', last_check_date=older,
        )
        f_never_1 = self._make_folder(
            conn_ok, 'SocioNever1', 'Partner C', last_check_date=False,
        )
        f_never_2 = self._make_folder(
            conn_ok, 'SocioNever2', 'Partner E', last_check_date=False,
        )

        synced_codes = []
        folder_cls = self.env['external.document.folder'].__class__
        conn_cls = self.env['external.document.connection'].__class__
        orig_refresh = folder_cls._microsoft_graph_refresh
        orig_token = conn_cls._microsoft_get_access_token

        def mock_token(self_c):
            return 'mock-token'

        def mock_refresh(self_f, token):
            synced_codes.append(self_f.origin_code)
            self_f.write({
                'last_check_date': datetime.utcnow().strftime(
                    '%Y-%m-%d %H:%M:%S'
                ),
                'state': 'active',
            })
            return True

        try:
            conn_cls._microsoft_get_access_token = mock_token
            folder_cls._microsoft_graph_refresh = mock_refresh
            folder_model = self.env['external.document.folder']
            res = folder_model._cron_sync_external_folders(batch_size=3)
        finally:
            conn_cls._microsoft_get_access_token = orig_token
            folder_cls._microsoft_graph_refresh = orig_refresh

        self.assertTrue(res)
        self.assertEqual(
            synced_codes,
            ['SocioNever1', 'SocioNever2', 'SocioOlder'],
        )
        self.assertNotIn(f_draft.origin_code, synced_codes)
        self.assertNotIn(f_newer.origin_code, synced_codes)

    def test_03_cron_error_isolation_and_rate_limit_stop(self):
        """Single folder failure does not abort batch; 429 stops batch."""
        self._isolate_existing_confirmed_connections()
        conn = self._make_conn(state='confirmed', name='C36 Isolation')
        f1 = self._make_folder(conn, 'Socio01', 'Partner 1')
        f2 = self._make_folder(conn, 'Socio02', 'Partner 2')
        f3 = self._make_folder(conn, 'Socio03', 'Partner 3')
        f4 = self._make_folder(conn, 'Socio04', 'Partner 4')

        folder_cls = self.env['external.document.folder'].__class__
        conn_cls = self.env['external.document.connection'].__class__
        orig_refresh = folder_cls._microsoft_graph_refresh
        orig_token = conn_cls._microsoft_get_access_token
        visited = []

        def mock_token(self_c):
            return 'mock-token'

        def mock_refresh(self_f, token):
            visited.append(self_f.origin_code)
            if self_f.origin_code == 'Socio01':
                raise ValidationError('Transient error on Socio01')
            if self_f.origin_code == 'Socio03':
                raise ValidationError('Rate limit exceeded (HTTP 429)')
            self_f.write({
                'last_check_date': datetime.utcnow().strftime(
                    '%Y-%m-%d %H:%M:%S'
                ),
                'state': 'active',
            })
            return True

        try:
            conn_cls._microsoft_get_access_token = mock_token
            folder_cls._microsoft_graph_refresh = mock_refresh
            self.env['external.document.folder']._cron_sync_external_folders(
                batch_size=10
            )
        finally:
            conn_cls._microsoft_get_access_token = orig_token
            folder_cls._microsoft_graph_refresh = orig_refresh

        self.assertEqual(visited, ['Socio01', 'Socio02', 'Socio03'])
        self.assertEqual(f1.state, 'error')
        self.assertEqual(f2.state, 'active')
        self.assertTrue(f2.last_check_date)
        self.assertEqual(f3.state, 'error')
        self.assertFalse(f4.last_check_date)

    def test_04_action_sync_selected_strict_selection(self):
        """Mass action syncs only selected folders and never falls back."""
        conn = self._make_conn(state='confirmed', name='C36 Mass')
        f1 = self._make_folder(conn, 'SocioSel1', 'Partner S1')
        f2 = self._make_folder(conn, 'SocioSel2', 'Partner S2')
        f_other = self._make_folder(conn, 'SocioOther', 'Partner S3')

        folder_cls = self.env['external.document.folder'].__class__
        conn_cls = self.env['external.document.connection'].__class__
        orig_refresh = folder_cls._microsoft_graph_refresh
        orig_token = conn_cls._microsoft_get_access_token
        synced = []

        def mock_token(self_c):
            return 'mock-token'

        def mock_refresh(self_f, token):
            synced.append(self_f.origin_code)
            self_f.write({
                'last_check_date': datetime.utcnow().strftime(
                    '%Y-%m-%d %H:%M:%S'
                ),
                'state': 'active',
            })
            return True

        try:
            conn_cls._microsoft_get_access_token = mock_token
            folder_cls._microsoft_graph_refresh = mock_refresh

            folder_model = self.env['external.document.folder']
            empty_res = folder_model.action_sync_selected()
            self.assertEqual(empty_res, {'type': 'ir.actions.client',
                                         'tag': 'reload'})
            self.assertEqual(synced, [])

            res = (f1 + f2).action_sync_selected()
            self.assertEqual(res, {'type': 'ir.actions.client',
                                   'tag': 'reload'})
        finally:
            conn_cls._microsoft_get_access_token = orig_token
            folder_cls._microsoft_graph_refresh = orig_refresh

        self.assertEqual(synced, ['SocioSel1', 'SocioSel2'])
        self.assertFalse(f_other.last_check_date)
