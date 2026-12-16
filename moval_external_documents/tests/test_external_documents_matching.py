# -*- coding: utf-8 -*-
# Copyright 2026 Moval Agroingeniería
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl.html).

import base64
from datetime import datetime, timedelta

from odoo.exceptions import AccessError, ValidationError
from odoo.tests import common


class TestExternalDocumentsModels(common.TransactionCase):

    def setUp(self):
        super(TestExternalDocumentsModels, self).setUp()
        self.connection = self.env['external.document.connection'].create({
            'name': 'Local test connection',
        })
        self.partner = self.env['res.partner'].create({
            'name': 'Local external documents test',
        })
        self.folder = self.env['external.document.folder'].create({
            'connection_id': self.connection.id,
            'origin_code': 'Fixture folder',
            'external_item_id': 'fixture-folder',
            'res_model': 'res.partner',
            'res_id': self.partner.id,
            'web_url': 'https://onedrive.live.com/',
        })
        self.document = self.env['external.document.file'].create({
            'folder_id': self.folder.id,
            'external_item_id': 'fixture-file',
            'name': 'Fixture.txt',
            'web_url': 'https://onedrive.live.com/',
        })

    def _create_user(self, login, group):
        return self.env['res.users'].with_context(
            no_reset_password=True).create({
                'name': login,
                'login': login,
                'groups_id': [(6, 0, [self.env.ref(group).id])],
                'company_id': self.env.user.company_id.id,
                'company_ids': [(6, 0, self.env.user.company_ids.ids)],
            })

    def test_partner_folders_and_documents(self):
        self.assertIn(self.folder, self.partner.folder_ids)
        self.assertIn(self.document, self.partner.external_file_ids)
        self.assertEqual(self.partner.document_count, 1)
        self.assertEqual(self.folder.file_count, 1)
        action = self.folder.action_open_web()
        self.assertEqual(action['type'], 'ir.actions.act_window')
        self.assertEqual(action['res_id'], self.folder.id)

    def test_internal_user_has_no_document_access(self):
        user = self._create_user('fixture-no-documents', 'base.group_user')
        with self.assertRaises(AccessError):
            self.folder.sudo(user).read(['origin_code'])
        self.assertFalse(self.partner.sudo(user).folder_ids)

    def test_portal_has_no_document_access(self):
        user = self._create_user(
            'fixture-portal-documents', 'base.group_portal'
        )
        with self.assertRaises(AccessError):
            self.document.sudo(user).read(['name'])

    def test_reader_cannot_read_tokens_or_refresh(self):
        user = self._create_user(
            'fixture-document-reader',
            'moval_external_documents.group_ext_doc_user',
        )
        self.assertEqual(
            self.folder.sudo(user).origin_code, 'Fixture folder'
        )
        with self.assertRaises(AccessError):
            self.connection.sudo(user).read(['access_token'])
        with self.assertRaises(AccessError):
            self.folder.sudo(user).action_refresh()

    def test_company_rules_apply_to_files_directly(self):
        user = self._create_user(
            'fixture-document-company',
            'moval_external_documents.group_ext_doc_user',
        )
        self.cr.execute(
            "INSERT INTO res_company (name, partner_id, currency_id, "
            "rml_header, rml_header2, rml_header3, rml_paper_format, "
            "fiscalyear_last_day, fiscalyear_last_month, po_lead, "
            "security_lead) VALUES ('Fixture other', %s, 1, 'h', 'h2', "
            "'h3', 'a4', 31, 12, 0.0, 0.0) RETURNING id",
            (self.partner.id,)
        )
        other_id = self.cr.fetchone()[0]
        other = self.env['res.company'].browse(other_id)
        self.folder.write({'company_id': other.id})
        found = self.env['external.document.file'].sudo(user).search([
            ('id', '=', self.document.id),
        ])
        self.assertFalse(found)

    def test_refresh_without_credentials_records_error(self):
        res = self.folder.action_refresh()
        self.assertFalse(res)
        self.assertEqual(self.folder.state, 'error')
        self.assertTrue(self.connection.last_error)

    def test_non_ascii_name_get(self):
        partner = self.env['res.partner'].create({
            'name': u'Rubio Castaño Emilio',
        })
        conn = self.env['external.document.connection'].create({
            'name': u'Conexión Villena',
            'provider': 'sharepoint',
        })
        folder = self.env['external.document.folder'].create({
            'connection_id': conn.id,
            'origin_code': u'Socio00125_Ñ',
            'external_item_id': 'fixture-folder-utf8',
            'res_model': 'res.partner',
            'res_id': partner.id,
        })
        doc = self.env['external.document.file'].create({
            'folder_id': folder.id,
            'external_item_id': 'fixture-file-utf8',
            'name': u'Autorización_Ñ.pdf',
            'file_size': 128,
        })
        self.assertIn(u'Conexión Villena', conn.name_get()[0][1])
        self.assertIn(u'Castaño', folder.name_get()[0][1])
        self.assertIn(u'Autorización_Ñ.pdf', doc.name_get()[0][1])

    def test_badger_url_validation(self):
        conn = self.env['external.document.connection'].create({
            'name': 'Badger connection test',
            'auth_method': 'badger',
        })
        valid_url = (
            'https://my.microsoftpersonalcontent.com/_api/v2.0/'
            'drives/949121E43D952CCB/items/949121E43D952CCB!93072/children'
        )
        self.assertEqual(conn._badger_url(valid_url), valid_url)
        valid_personal = (
            '/personal/949121e43d952ccb/_api/v2.0/'
            'drives/949121E43D952CCB/items/949121E43D952CCB!93072/children'
        )
        self.assertEqual(
            conn._badger_url(valid_personal),
            'https://my.microsoftpersonalcontent.com' + valid_personal,
        )
        with self.assertRaises(ValidationError):
            conn._badger_url('https://evil.com/fake')
        with self.assertRaises(ValidationError):
            conn._badger_url('https://my.microsoftpersonalcontent.com/admin')

    def test_badger_next_link_canonical_path(self):
        """Badger nextLink may add /personal/<cid> and encode the item id."""
        conn = self.env['external.document.connection'].create({
            'name': 'Badger nextLink test',
            'auth_method': 'badger',
        })
        host = 'https://my.microsoftpersonalcontent.com'
        first = (
            host + '/_api/v2.0/drives/949121E43D952CCB/items/'
            '949121E43D952CCB!93072/children'
        )
        expected = first.replace(host, '')
        accepted = [
            first + '?$skiptoken=abc',
            host + '/personal/949121e43d952ccb/_api/v2.0/drives/'
            '949121e43d952ccb/items/949121E43D952CCB%2193072/children'
            '?$skiptoken=abc&$top=20',
            host + "/personal/949121e43d952ccb/_api/v2.0/drives/"
            "949121E43D952CCB/items('949121E43D952CCB%2193072')/children"
            "?$skiptoken=abc",
        ]
        for next_link in accepted:
            self.assertEqual(
                conn._badger_url(next_link, expected_path=expected),
                next_link,
            )
        rejected = [
            # Another drive
            host + '/personal/949121e43d952ccb/_api/v2.0/drives/'
            'AAAAAAAAAAAAAAAA/items/949121E43D952CCB!93072/children',
            # Another item
            host + '/_api/v2.0/drives/949121E43D952CCB/items/'
            '949121E43D952CCB!99999/children',
            # Not children
            host + '/_api/v2.0/drives/949121E43D952CCB/items/'
            '949121E43D952CCB!93072',
            # Other host, plain http and embedded credentials
            'https://evil.com/_api/v2.0/drives/949121E43D952CCB/items/'
            '949121E43D952CCB!93072/children',
            first.replace('https://', 'http://'),
            first.replace('https://', 'https://user:pw@'),
            # Path traversal and unsupported query
            host + '/_api/v2.0/drives/949121E43D952CCB/items/'
            '949121E43D952CCB!93072/children/../x',
            first + '?$expand=children',
        ]
        for next_link in rejected:
            with self.assertRaises(ValidationError):
                conn._badger_url(next_link, expected_path=expected)

    def test_reader_cannot_read_badger_tokens(self):
        user = self._create_user(
            'fixture-badger-reader',
            'moval_external_documents.group_ext_doc_user',
        )
        badger_conn = self.env['external.document.connection'].create({
            'name': 'Badger token isolation test',
            'auth_method': 'badger',
            'badger_token': 'secret-badger-token',
        })
        with self.assertRaises(AccessError):
            badger_conn.sudo(user).read(['badger_token'])

    def test_discover_remote_folders_mocked(self):
        conn = self.env['external.document.connection'].create({
            'name': 'Discovery test connection',
            'auth_method': 'oauth',
            'access_token': 'dummy-token',
            'drive_id': 'test-drive',
            'root_folder_id': 'test-root',
        })

        mock_payload_page1 = {
            'value': [
                {
                    'id': 'folder-1',
                    'name': 'Socio00100',
                    'folder': {'childCount': 5},
                    'size': 1024,
                    'webUrl': 'https://onedrive.live.com/test1',
                },
                {
                    'id': 'file-1',
                    'name': 'document.pdf',
                    'file': {'mimeType': 'application/pdf'},
                    'size': 2048,
                },
            ],
            '@odata.nextLink': (
                'https://graph.microsoft.com/v1.0/drives/test-drive/'
                'items/test-root/children?$skiptoken=page2'
            ),
        }
        mock_payload_page2 = {
            'value': [
                {
                    'id': 'folder-2',
                    'name': 'Socio00200',
                    'folder': {'childCount': 2},
                    'size': 512,
                    'webUrl': 'https://onedrive.live.com/test2',
                },
            ],
        }

        def mock_request(self_conn, url, params=None):
            res = mock_payload_page1
            if 'skiptoken=page2' in url:
                res = mock_payload_page2
            return res

        original_req = conn.__class__._microsoft_graph_request
        original_tok = conn.__class__._microsoft_get_access_token
        try:
            conn.__class__._microsoft_graph_request = mock_request
            conn.__class__._microsoft_get_access_token = (
                lambda self_conn: 'dummy-token'
            )
            res = conn.discover_remote_folders(batch_size=10, max_pages=5)
            self.assertTrue(res['completed'])
            self.assertEqual(res['count'], 2)
            self.assertEqual(res['total_count'], 2)
            self.assertEqual(res['state'], 'done')
            self.assertEqual(len(res['folders']), 2)
            self.assertEqual(res['folders'][0]['name'], 'Socio00100')
            self.assertEqual(res['folders'][1]['name'], 'Socio00200')
        finally:
            conn.__class__._microsoft_graph_request = original_req
            conn.__class__._microsoft_get_access_token = original_tok

    def test_discover_remote_folders_resumption_and_remanent(self):
        """Test bounded batch discovery with page cuts and resumption."""
        conn = self.env['external.document.connection'].create({
            'name': 'Discovery Resumption Connection',
            'auth_method': 'oauth',
            'access_token': 'dummy-token',
            'drive_id': 'test-drive',
            'root_folder_id': 'test-root',
        })

        # Page 1: 15 folders + 5 files (total 20 items) with nextLink
        page1_items = []
        for i in range(1, 16):
            page1_items.append({
                'id': 'folder-p1-%d' % i,
                'name': 'Socio00%03d' % i,
                'folder': {'childCount': 1},
                'size': 100,
                'webUrl': 'https://onedrive.live.com/p1-%d' % i,
            })
        for j in range(1, 6):
            page1_items.append({
                'id': 'file-p1-%d' % j,
                'name': 'file-%d.pdf' % j,
                'file': {'mimeType': 'application/pdf'},
                'size': 200,
            })

        mock_page1 = {
            'value': page1_items,
            '@odata.nextLink': (
                'https://graph.microsoft.com/v1.0/drives/test-drive/'
                'items/test-root/children?$skiptoken=page2token'
            ),
        }

        # Page 2: 5 folders, no nextLink
        page2_items = []
        for k in range(16, 21):
            page2_items.append({
                'id': 'folder-p2-%d' % k,
                'name': 'Socio00%03d' % k,
                'folder': {'childCount': 1},
                'size': 100,
                'webUrl': 'https://onedrive.live.com/p2-%d' % k,
            })

        mock_page2 = {
            'value': page2_items,
        }

        def mock_request(self_conn, url, params=None):
            res = mock_page1
            if 'skiptoken=page2token' in url:
                res = mock_page2
            return res

        original_req = conn.__class__._microsoft_graph_request
        original_tok = conn.__class__._microsoft_get_access_token
        try:
            conn.__class__._microsoft_graph_request = mock_request
            conn.__class__._microsoft_get_access_token = (
                lambda self_conn: 'dummy-token'
            )

            # Batch 1: batch_size=5 -> cuts inside page 1 (10 remanents left)
            res1 = conn.discover_remote_folders(
                batch_size=5, max_pages=1, resume=False
            )
            self.assertFalse(res1['completed'])
            self.assertEqual(res1['state'], 'paused')
            self.assertEqual(res1['count'], 5)
            self.assertEqual(res1['total_count'], 5)
            self.assertEqual(conn.discovery_folder_count, 5)

            # Batch 2: batch_size=5 -> fills batch solely from remanents
            # without fetching page 2 or overwriting remaining remanents
            res2 = conn.discover_remote_folders(
                batch_size=5, max_pages=2, resume=True
            )
            self.assertFalse(res2['completed'])
            self.assertEqual(res2['state'], 'paused')
            self.assertEqual(res2['count'], 5)
            self.assertEqual(res2['total_count'], 10)
            self.assertEqual(conn.discovery_folder_count, 10)

            # Batch 3: resume=True, batch_size=10 -> 5 remanents + 5 page 2
            res3 = conn.discover_remote_folders(
                batch_size=10, max_pages=2, resume=True
            )
            self.assertTrue(res3['completed'])
            self.assertEqual(res3['state'], 'done')
            self.assertEqual(res3['count'], 10)
            self.assertEqual(res3['total_count'], 20)
            self.assertEqual(conn.discovery_folder_count, 20)

            # Re-running resume on completed discovery does not restart
            res4 = conn.discover_remote_folders(batch_size=10, resume=True)
            self.assertTrue(res4['completed'])
            self.assertEqual(res4['count'], 0)
            self.assertEqual(res4['total_count'], 20)
            self.assertEqual(res4['state'], 'done')

            # Clean reset
            conn.action_reset_discovery()
            self.assertEqual(conn.discovery_state, 'idle')
            self.assertEqual(conn.discovery_folder_count, 0)
        finally:
            conn.__class__._microsoft_graph_request = original_req
            conn.__class__._microsoft_get_access_token = original_tok

    def test_sync_children_keeps_subfolder_files_available(self):
        """Files discovered inside subfolders stay available after sync."""
        self.connection.write({'drive_id': 'test-drive'})
        self.folder.write({'external_drive_id': 'test-drive'})

        def mock_collection(self_conn, endpoint, params=None):
            items = []
            if '/items/fixture-folder/children' in endpoint:
                items = [
                    {
                        'id': 'root-file-1',
                        'name': 'root.pdf',
                        'file': {'mimeType': 'application/pdf'},
                        'size': 100,
                    },
                    {
                        'id': 'sub-folder-1',
                        'name': 'Escrituras',
                        'folder': {'childCount': 1},
                    },
                ]
            elif '/items/sub-folder-1/children' in endpoint:
                items = [
                    {
                        'id': 'sub-file-1',
                        'name': 'escritura.pdf',
                        'file': {'mimeType': 'application/pdf'},
                        'size': 250,
                    },
                ]
            return items

        orig_coll = self.connection.__class__._microsoft_graph_collection
        try:
            self.connection.__class__._microsoft_graph_collection = (
                mock_collection
            )
            self.folder._microsoft_graph_sync_children(
                'dummy-token', 'fixture-folder'
            )
            root_file = self.env['external.document.file'].search([
                ('folder_id', '=', self.folder.id),
                ('external_item_id', '=', 'root-file-1'),
            ], limit=1)
            sub_file = self.env['external.document.file'].search([
                ('folder_id', '=', self.folder.id),
                ('external_item_id', '=', 'sub-file-1'),
            ], limit=1)
            self.assertEqual(root_file.state, 'available')
            self.assertEqual(sub_file.state, 'available')
            self.assertEqual(self.document.state, 'missing')
        finally:
            self.connection.__class__._microsoft_graph_collection = orig_coll

    def test_append_authkey_to_url_badger_connection(self):
        """Badger connection builds browse URL with redeem and no authkey."""
        conn = self.env['external.document.connection'].create({
            'name': 'Badger authkey test',
            'auth_method': 'badger',
            'shared_link': 'https://onedrive.live.com/?id=abc123',
            'drive_id': '949121E43D952CCB',
            'root_path': 'SOCIOS',
            'badger_token': 'test-badger-token-value',
            'badger_token_expires_at': (
                datetime.utcnow() + timedelta(hours=1)
            ).strftime('%Y-%m-%d %H:%M:%S'),
        })
        folder_badger = self.env['external.document.folder'].create({
            'connection_id': conn.id,
            'origin_code': 'Badger folder',
            'external_item_id': 'badger-folder',
            'res_model': 'res.partner',
            'res_id': self.partner.id,
            'web_url': 'https://onedrive.live.com/?id=xyz789',
        })
        doc_badger = self.env['external.document.file'].create({
            'folder_id': folder_badger.id,
            'external_item_id': 'badger-file',
            'name': 'test.pdf',
            'web_url': 'https://onedrive.live.com/?id=def456',
        })
        folder_action = folder_badger.action_open_web()
        self.assertNotIn('authkey=', folder_action['url'])
        self.assertIn('redeem=', folder_action['url'])
        self.assertIn('v=validatepermission', folder_action['url'])
        self.assertIn('id=badger-folder', folder_action['url'])
        self.assertEqual(folder_action['target'], 'new')
        doc_url = doc_badger.action_open_web()['url']
        self.assertNotIn('authkey=', doc_url)
        self.assertIn('redeem=', doc_url)
        self.assertIn('id=badger-file', doc_url)

    def test_append_authkey_to_url_non_badger_connection(self):
        """OAuth folder opens internal view; file keeps its web URL."""
        conn_oauth = self.env['external.document.connection'].create({
            'name': 'OAuth connection',
            'auth_method': 'oauth',
            'access_token': 'oauth-dummy',
        })
        folder_oauth = self.env['external.document.folder'].create({
            'connection_id': conn_oauth.id,
            'origin_code': 'OAuth folder',
            'external_item_id': 'oauth-folder',
            'res_model': 'res.partner',
            'res_id': self.partner.id,
            'web_url': 'https://onedrive.live.com/?id=oauth123',
        })
        doc_oauth = self.env['external.document.file'].create({
            'folder_id': folder_oauth.id,
            'external_item_id': 'oauth-file',
            'name': 'oauth.pdf',
            'web_url': 'https://onedrive.live.com/?id=oauth456',
        })
        folder_action = folder_oauth.action_open_web()
        self.assertEqual(folder_action['type'], 'ir.actions.act_window')
        self.assertEqual(
            folder_action['res_model'], 'external.document.folder'
        )
        self.assertEqual(folder_action['res_id'], folder_oauth.id)
        self.assertEqual(
            doc_oauth.action_open_web()['url'],
            'https://onedrive.live.com/?id=oauth456',
        )

    def test_append_authkey_to_url_missing_shared_link(self):
        """Missing shared_link in Badger mode raises ValidationError."""
        conn_no_link = self.env['external.document.connection'].create({
            'name': 'Badger no link',
            'auth_method': 'badger',
            'badger_token': 'test-token',
            'badger_token_expires_at': (
                datetime.utcnow() + timedelta(hours=1)
            ).strftime('%Y-%m-%d %H:%M:%S'),
        })
        folder_no_link = self.env['external.document.folder'].create({
            'connection_id': conn_no_link.id,
            'origin_code': 'No link folder',
            'external_item_id': 'nolink-folder',
            'res_model': 'res.partner',
            'res_id': self.partner.id,
            'web_url': 'https://onedrive.live.com/?id=nolink',
        })
        self.assertFalse(folder_no_link.effective_web_url)
        with self.assertRaises(ValidationError):
            folder_no_link.action_open_web()

    def test_append_authkey_to_url_already_has_param(self):
        """If authkey is present, _append_redeem_to_url leaves unchanged."""
        conn = self.env['external.document.connection'].create({
            'name': 'Already has authkey',
            'auth_method': 'badger',
            'shared_link': 'https://onedrive.live.com/?id=abc123',
            'badger_token': 'test-token',
            'badger_token_expires_at': (
                datetime.utcnow() + timedelta(hours=1)
            ).strftime('%Y-%m-%d %H:%M:%S'),
        })
        raw_url = 'https://onedrive.live.com/?id=abc&authkey=old-token'
        self.assertEqual(
            conn._append_redeem_to_url(raw_url),
            raw_url,
        )

    def test_append_authkey_to_url_expiring_token(self):
        """Expired token adds redeem without failing or leaking old token."""
        conn = self.env['external.document.connection'].create({
            'name': 'Expired token test',
            'auth_method': 'badger',
            'shared_link': 'https://onedrive.live.com/?id=abc123',
            'drive_id': '949121E43D952CCB',
            'root_path': 'SOCIOS',
            'badger_token': 'expired-token',
            'badger_token_expires_at': (
                datetime.utcnow() - timedelta(hours=1)
            ).strftime('%Y-%m-%d %H:%M:%S'),
        })
        folder = self.env['external.document.folder'].create({
            'connection_id': conn.id,
            'origin_code': 'Expired folder',
            'external_item_id': 'expired-folder',
            'res_model': 'res.partner',
            'res_id': self.partner.id,
            'web_url': 'https://onedrive.live.com/?id=exp',
        })
        original_refresh = conn.__class__._badger_refresh_token
        try:
            conn.__class__._badger_refresh_token = (
                lambda self_conn: (_ for _ in ()).throw(
                    ValidationError('Offline')
                )
            )
            url = folder.action_open_web()['url']
            self.assertIn('redeem=', url)
            self.assertNotIn('authkey=', url)
        finally:
            conn.__class__._badger_refresh_token = original_refresh

    def test_append_authkey_to_url_adds_redeem_for_onedrive(self):
        """onedrive.live.com URLs receive the redeem parameter."""
        conn = self.env['external.document.connection'].create({
            'name': 'Redeem param test',
            'auth_method': 'badger',
            'shared_link': 'https://onedrive.live.com/?id=abc123',
            'drive_id': '949121E43D952CCB',
            'root_path': 'SOCIOS',
            'badger_token': 'test-token',
            'badger_token_expires_at': (
                datetime.utcnow() + timedelta(hours=1)
            ).strftime('%Y-%m-%d %H:%M:%S'),
        })
        folder = self.env['external.document.folder'].create({
            'connection_id': conn.id,
            'origin_code': 'Redeem folder',
            'external_item_id': 'redeem-folder',
            'res_model': 'res.partner',
            'res_id': self.partner.id,
            'web_url': 'https://onedrive.live.com/?id=xyz',
        })
        action = folder.action_open_web()
        expected_redeem = base64.urlsafe_b64encode(
            conn.shared_link.encode('utf-8')
        ).decode('utf-8').rstrip('=')
        self.assertIn('redeem={}'.format(expected_redeem), action['url'])
        # Calling a second time on already-redeemed URL does not duplicate.
        self.assertEqual(
            conn._append_redeem_to_url(action['url']).count('redeem='), 1
        )

    def test_append_authkey_to_url_no_redeem_for_non_onedrive(self):
        """Non-onedrive URLs do not receive the redeem parameter."""
        conn = self.env['external.document.connection'].create({
            'name': 'Non-onedrive test',
            'auth_method': 'badger',
            'shared_link': 'https://onedrive.live.com/?id=abc123',
            'badger_token': 'test-token',
            'badger_token_expires_at': (
                datetime.utcnow() + timedelta(hours=1)
            ).strftime('%Y-%m-%d %H:%M:%S'),
        })
        self.assertNotIn(
            'redeem=',
            conn._append_redeem_to_url('https://example.com/folder'),
        )

    def test_get_file_download_url_returns_signed_url(self):
        """_get_file_download_url returns a pre-signed URL via Graph."""
        conn = self.env['external.document.connection'].create({
            'name': 'Download URL test',
            'auth_method': 'oauth',
            'access_token': 'dummy-token',
            'drive_id': 'test-drive',
        })
        mock_result = {
            '@microsoft.graph.downloadUrl': (
                'https://download.example.com/signed-url?token=abc'
            ),
        }

        def mock_request(self_conn, url, params=None):
            return mock_result

        original_req = conn.__class__._microsoft_graph_request
        try:
            conn.__class__._microsoft_graph_request = mock_request
            download_url = conn._get_file_download_url(
                'test-drive', 'test-item-id'
            )
            self.assertEqual(
                download_url,
                'https://download.example.com/signed-url?token=abc',
            )
        finally:
            conn.__class__._microsoft_graph_request = original_req

    def test_get_file_download_url_returns_false_on_error(self):
        """_get_file_download_url returns False when the request fails."""
        conn = self.env['external.document.connection'].create({
            'name': 'Download URL error test',
            'auth_method': 'oauth',
            'access_token': 'dummy-token',
            'drive_id': 'test-drive',
        })

        def mock_request_fail(self_conn, url, params=None):
            raise Exception('Network error')

        original_req = conn.__class__._microsoft_graph_request
        try:
            conn.__class__._microsoft_graph_request = mock_request_fail
            download_url = conn._get_file_download_url(
                'test-drive', 'test-item-id'
            )
            self.assertFalse(download_url)
        finally:
            conn.__class__._microsoft_graph_request = original_req

    def test_file_action_open_web_uses_download_url_when_available(self):
        """File action_open_web prefers pre-signed download URL."""
        conn = self.env['external.document.connection'].create({
            'name': 'File download URL test',
            'auth_method': 'badger',
            'shared_link': 'https://onedrive.live.com/?id=abc123',
            'badger_token': 'test-token',
            'badger_token_expires_at': (
                datetime.utcnow() + timedelta(hours=1)
            ).strftime('%Y-%m-%d %H:%M:%S'),
            'drive_id': 'test-drive',
        })
        folder = self.env['external.document.folder'].create({
            'connection_id': conn.id,
            'origin_code': 'File download folder',
            'external_item_id': 'file-dl-folder',
            'res_model': 'res.partner',
            'res_id': self.partner.id,
            'external_drive_id': 'test-drive',
            'web_url': 'https://onedrive.live.com/?id=folder',
        })
        doc = self.env['external.document.file'].create({
            'folder_id': folder.id,
            'external_item_id': 'file-dl-item',
            'name': 'downloaded.pdf',
            'web_url': 'https://onedrive.live.com/?id=web',
        })

        mock_download = (
            'https://download.example.com/signed?token=xyz'
        )
        seen_urls = []

        def mock_request(self_conn, url, params=None):
            seen_urls.append(self_conn._graph_url(url))
            return {'@microsoft.graph.downloadUrl': mock_download}

        original_req = conn.__class__._microsoft_graph_request
        try:
            conn.__class__._microsoft_graph_request = mock_request
            action = doc.action_open_web()
            self.assertIn(mock_download, action['url'])
            self.assertTrue(seen_urls)
            self.assertIn('/items/file-dl-item', seen_urls[0])
        finally:
            conn.__class__._microsoft_graph_request = original_req

    def test_file_action_open_web_falls_back_to_web_url(self):
        """File action_open_web falls back to browse URL on download fail."""
        conn = self.env['external.document.connection'].create({
            'name': 'File fallback test',
            'auth_method': 'badger',
            'shared_link': 'https://onedrive.live.com/?id=abc123',
            'root_path': 'SOCIOS',
            'badger_token': 'test-token',
            'badger_token_expires_at': (
                datetime.utcnow() + timedelta(hours=1)
            ).strftime('%Y-%m-%d %H:%M:%S'),
            'drive_id': 'test-drive',
        })
        folder = self.env['external.document.folder'].create({
            'connection_id': conn.id,
            'origin_code': 'Fallback folder',
            'external_item_id': 'fallback-folder',
            'res_model': 'res.partner',
            'res_id': self.partner.id,
            'external_drive_id': 'test-drive',
            'web_url': 'https://onedrive.live.com/?id=web',
        })
        doc = self.env['external.document.file'].create({
            'folder_id': folder.id,
            'external_item_id': 'fallback-item',
            'name': 'fallback.pdf',
            'web_url': 'https://onedrive.live.com/?id=web',
        })

        def mock_request_fail(self_conn, url, params=None):
            raise Exception('Network error')

        original_req = conn.__class__._microsoft_graph_request
        try:
            conn.__class__._microsoft_graph_request = mock_request_fail
            action = doc.action_open_web()
            self.assertNotIn('authkey=', action['url'])
            self.assertIn('redeem=', action['url'])
            self.assertIn('v=validatepermission', action['url'])
            self.assertIn('id=fallback-item', action['url'])
        finally:
            conn.__class__._microsoft_graph_request = original_req

    def test_reader_user_can_open_badger_folder_and_file(self):
        """Read-only ext_doc user can open Badger links without AccessError."""
        reader = self._create_user(
            'fixture-badger-open-reader',
            'moval_external_documents.group_ext_doc_user',
        )
        no_access_user = self._create_user(
            'fixture-badger-no-access',
            'base.group_user',
        )
        conn = self.env['external.document.connection'].create({
            'name': 'Badger reader open test',
            'auth_method': 'badger',
            'shared_link': 'https://onedrive.live.com/?id=root123',
            'root_path': 'SOCIOS',
            'badger_token': 'reader-badger-token',
            'badger_token_expires_at': (
                datetime.utcnow() + timedelta(hours=1)
            ).strftime('%Y-%m-%d %H:%M:%S'),
            'drive_id': '949121E43D952CCB',
        })
        folder = self.env['external.document.folder'].create({
            'connection_id': conn.id,
            'origin_code': 'Reader folder',
            'external_item_id': '949121E43D952CCB!100',
            'res_model': 'res.partner',
            'res_id': self.partner.id,
            'external_drive_id': '949121E43D952CCB',
            'web_url': 'https://onedrive.live.com/?id=sub100',
        })
        doc = self.env['external.document.file'].create({
            'folder_id': folder.id,
            'external_item_id': '949121E43D952CCB!200',
            'name': 'dni.pdf',
            'web_url': 'https://onedrive.live.com/?id=file200',
        })

        folder_action = folder.sudo(reader).action_open_web()
        self.assertIn('redeem=', folder_action['url'])
        self.assertNotIn('authkey=', folder_action['url'])
        self.assertIn('v=validatepermission', folder_action['url'])
        self.assertIn('949121E43D952CCB%21100', folder_action['url'])

        def mock_req(self_conn, url, params=None):
            validated = self_conn._graph_url(url)
            self.assertIn('949121E43D952CCB%21200', validated)
            return {
                '@microsoft.graph.downloadUrl': (
                    'https://download.example.com/dni.pdf?sig=1'
                ),
            }

        original_req = conn.__class__._microsoft_graph_request
        try:
            conn.__class__._microsoft_graph_request = mock_req
            doc_action = doc.sudo(reader).action_open_web()
            self.assertEqual(
                doc_action['url'],
                'https://download.example.com/dni.pdf?sig=1',
            )
        finally:
            conn.__class__._microsoft_graph_request = original_req

        with self.assertRaises(AccessError):
            folder.sudo(no_access_user).action_open_web()
        with self.assertRaises(AccessError):
            doc.sudo(no_access_user).action_open_web()

    def test_discover_remote_folders_badger_sets_browse_path(self):
        """Badger discovery computes browse_path for discovered folders."""
        conn = self.env['external.document.connection'].create({
            'name': 'Badger discovery browse_path test',
            'auth_method': 'badger',
            'shared_link': 'https://onedrive.live.com/?id=root999',
            'badger_token': 'badger-disc-token',
            'badger_token_expires_at': (
                datetime.utcnow() + timedelta(hours=1)
            ).strftime('%Y-%m-%d %H:%M:%S'),
            'drive_id': '949121E43D952CCB',
            'root_folder_id': '949121E43D952CCB!1',
            'root_path': 'SOCIOS',
        })
        mock_page = {
            'value': [{
                'id': '949121E43D952CCB!55',
                'name': 'Socio00055',
                'folder': {'childCount': 3},
                'size': 123,
                'webUrl': 'https://onedrive.live.com/?id=sub55',
            }],
        }
        orig_req = conn.__class__._microsoft_graph_request
        orig_tok = conn.__class__._microsoft_get_access_token
        try:
            conn.__class__._microsoft_graph_request = (
                lambda self_conn, url, params=None: mock_page
            )
            conn.__class__._microsoft_get_access_token = (
                lambda self_conn: 'badger-disc-token'
            )
            res = conn.discover_remote_folders(batch_size=10, max_pages=1)
            self.assertEqual(res['count'], 1)
            self.assertEqual(
                res['folders'][0]['browse_path'],
                'SOCIOS/Socio00055',
            )
        finally:
            conn.__class__._microsoft_graph_request = orig_req
            conn.__class__._microsoft_get_access_token = orig_tok

    def test_effective_web_url_and_explorer_html(self):
        """effective_web_url injects Badger params and explorer renders."""
        conn = self.env['external.document.connection'].create({
            'name': 'Badger effective url test',
            'auth_method': 'badger',
            'shared_link': 'https://onedrive.live.com/?id=root123',
            'drive_id': '949121E43D952CCB',
            'root_path': 'SOCIOS',
            'badger_token': 'cached-badger-tok',
            'badger_token_expires_at': (
                datetime.utcnow() + timedelta(hours=1)
            ).strftime('%Y-%m-%d %H:%M:%S'),
        })
        folder = self.env['external.document.folder'].create({
            'connection_id': conn.id,
            'origin_code': 'Socio00088',
            'external_item_id': 'item-88',
            'res_model': 'res.partner',
            'res_id': self.partner.id,
            'web_url': 'https://onedrive.live.com/?id=sub88',
        })
        self.assertIn('redeem=', folder.effective_web_url)
        self.assertIn('id=item-88', folder.effective_web_url)
        self.assertIn('v=validatepermission', folder.effective_web_url)
        self.assertNotIn('authkey=', folder.effective_web_url)
        self.assertIn(
            '/moval_external_documents/tree/%s' % folder.id,
            folder.ext_doc_explorer_html,
        )
        self.assertEqual(self.partner.folder_count, 2)
        self.assertIn(
            '/moval_external_documents/partner/%s/tree' % self.partner.id,
            self.partner.ext_doc_explorer_html,
        )
