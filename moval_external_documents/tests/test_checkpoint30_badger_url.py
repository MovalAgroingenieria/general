# -*- coding: utf-8 -*-
# Copyright 2026 Moval Agroingeniería
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl.html).

"""Tests for Badger browse URLs, browse_path sync, and read-only GET."""

from datetime import datetime, timedelta

from odoo.addons.moval_external_documents.controllers import main as main_ctrl
from odoo.exceptions import ValidationError
from odoo.tests import common


class TestCheckpoint30BadgerUrl(common.TransactionCase):
    """Validate _onedrive_browse_url, browse_path sync, and no fallback."""

    def _make_badger_conn(self, extra=None):
        defaults = {
            'name': 'Badger checkpoint-30 test',
            'auth_method': 'badger',
            'shared_link': 'https://onedrive.live.com/?id=root123',
            'drive_id': '949121E43D952CCB',
            'root_folder_id': '949121E43D952CCB!93072',
            'badger_token': 'c30-token',
            'badger_token_expires_at': (
                datetime.utcnow() + timedelta(hours=1)
            ).strftime('%Y-%m-%d %H:%M:%S'),
        }
        if extra:
            defaults.update(extra)
        return self.env['external.document.connection'].create(defaults)

    def _make_folder(self, connection, origin_code='Socio00001', extra=None):
        partner = self.env['res.partner'].create({
            'name': 'C30 test partner',
        })
        web_url = 'https://onedrive.live.com/?cid=9491&id=sub%s' % (
            origin_code or 'none'
        )
        vals = {
            'connection_id': connection.id,
            'origin_code': origin_code,
            'external_item_id': 'item-%s' % origin_code,
            'res_model': 'res.partner',
            'res_id': partner.id,
            'web_url': web_url,
        }
        if extra:
            vals.update(extra)
        return self.env['external.document.folder'].create(vals)

    def test_effective_web_url_uses_item_id_and_validatepermission(self):
        """effective_web_url builds item URL with validatepermission."""
        conn = self._make_badger_conn(extra={'root_path': 'SOCIOS'})
        folder = self._make_folder(conn, origin_code='Socio00001')
        url = folder.effective_web_url
        self.assertIn('onedrive.live.com', url)
        self.assertIn('id=item-Socio00001', url)
        self.assertIn('cid=949121E43D952CCB', url)
        self.assertIn('ithint=folder', url)
        self.assertIn('redeem=', url)
        self.assertIn('v=validatepermission', url)
        self.assertNotIn('authkey=', url)
        self.assertNotIn('migratedtospo=', url)
        self.assertNotIn('fromShare=', url)

    def test_effective_web_url_works_without_root_path_using_item_id(self):
        """Even without root_path, external_item_id builds exact folder URL."""
        conn = self._make_badger_conn(extra={'root_path': False})
        folder = self._make_folder(
            conn,
            origin_code='Socio00042',
            extra={'external_item_id': '949121E43D952CCB!96542'},
        )
        url = folder.effective_web_url
        self.assertIn('id=949121E43D952CCB%2196542', url)
        self.assertIn('redeem=', url)
        self.assertIn('v=validatepermission', url)

    def test_effective_web_url_false_without_item_id_and_browse_path(self):
        """Without item_id or browse_path, no misleading legacy fallback."""
        conn = self._make_badger_conn(extra={'root_path': False})
        folder = self._make_folder(
            conn,
            origin_code=False,
            extra={'origin_code': 'SocioNoPath', 'external_item_id': ''},
        )
        self.assertFalse(folder.effective_web_url)

    def test_action_open_web_uses_validatepermission_url(self):
        """action_open_web returns item URL with validatepermission."""
        conn = self._make_badger_conn(extra={'root_path': 'SOCIOS'})
        folder = self._make_folder(conn, origin_code='Socio00001')
        action = folder.action_open_web()
        self.assertIn('id=item-Socio00001', action['url'])
        self.assertIn('redeem=', action['url'])
        self.assertIn('v=validatepermission', action['url'])
        self.assertNotIn('authkey=', action['url'])

    def test_action_open_web_raises_when_no_shared_link(self):
        """action_open_web raises ValidationError without shared_link."""
        conn = self._make_badger_conn(extra={
            'root_path': False,
            'shared_link': False,
        })
        folder = self._make_folder(conn, origin_code='Socio00001')
        with self.assertRaises(ValidationError):
            folder.action_open_web()

    def test_sync_children_badger_cid_preserves_parent_browse_path(self):
        """Sync resolves root_path and passes valid _badger_url endpoints."""
        conn = self._make_badger_conn(extra={
            'cid': '949121e43d952ccb',
            'root_path': False,
        })
        folder = self._make_folder(
            conn,
            origin_code='SOCIO00001',
            extra={
                'external_drive_id': '949121E43D952CCB',
                'external_item_id': '949121E43D952CCB!101',
            },
        )
        seen_endpoints = []

        def mock_ensure(self_conn):
            self_conn.write({'root_path': 'SOCIOS'})
            return True

        def mock_collection(self_conn, endpoint, params=None):
            seen_endpoints.append(endpoint)
            # Verify endpoint actually passes _badger_url without mocking!
            self_conn._badger_url(endpoint)
            items = []
            if '949121E43D952CCB%21101' in endpoint:
                items = [
                    {
                        'id': 'file-root-1',
                        'name': 'DNI.pdf',
                        'file': {'mimeType': 'application/pdf'},
                        'size': 120,
                    },
                    {
                        'id': 'sub-dir-1',
                        'name': 'Escrituras',
                        'folder': {'childCount': 1},
                    },
                ]
            elif 'sub-dir-1' in endpoint:
                items = [
                    {
                        'id': 'file-sub-1',
                        'name': 'Escritura.pdf',
                        'file': {'mimeType': 'application/pdf'},
                        'size': 450,
                    },
                ]
            return items

        orig_ensure = conn.__class__._ensure_root_path
        orig_coll = conn.__class__._microsoft_graph_collection
        try:
            conn.__class__._ensure_root_path = mock_ensure
            conn.__class__._microsoft_graph_collection = mock_collection
            folder._microsoft_graph_sync_children(
                'c30-token', '949121E43D952CCB!101'
            )
            self.assertTrue(any(
                '/personal/949121e43d952ccb/_api/v2.0/drives/' in ep
                for ep in seen_endpoints
            ))
            self.assertEqual(folder.browse_path, 'SOCIOS/SOCIO00001')
            root_file = self.env['external.document.file'].search([
                ('folder_id', '=', folder.id),
                ('external_item_id', '=', 'file-root-1'),
            ], limit=1)
            sub_file = self.env['external.document.file'].search([
                ('folder_id', '=', folder.id),
                ('external_item_id', '=', 'file-sub-1'),
            ], limit=1)
            self.assertEqual(
                root_file.browse_path, 'SOCIOS/SOCIO00001/DNI.pdf'
            )
            self.assertEqual(
                sub_file.browse_path,
                'SOCIOS/SOCIO00001/Escrituras/Escritura.pdf',
            )
        finally:
            conn.__class__._ensure_root_path = orig_ensure
            conn.__class__._microsoft_graph_collection = orig_coll

    def test_get_tree_visual_does_not_mutate_or_sync(self):
        """GET tree routes must remain strictly read-only without sync."""
        conn = self._make_badger_conn(extra={'root_path': 'SOCIOS'})
        folder = self._make_folder(conn, origin_code='Socio00099', extra={
            'last_check_date': False,
            'state': 'active',
        })
        ctrl = main_ctrl.ExternalDocumentController()
        self.assertFalse(hasattr(ctrl, '_lazy_sync_folder'))
        self.assertFalse(hasattr(ctrl, '_compute_legacy_web_url'))

        class FakeRequest(object):
            def __init__(self, env):
                self.env = env

            def render(self, template, values):
                return {'template': template, 'values': values}

            def not_found(self):
                return '404'

        orig_request = main_ctrl.request
        try:
            main_ctrl.request = FakeRequest(self.env)
            res = ctrl.tree_visual(folder.id)
            self.assertEqual(
                res['template'],
                'moval_external_documents.tree_visual_template',
            )
            self.assertEqual(res['values']['folders'][0]['name'], 'Socio00099')
            self.assertIn(
                'id=item-Socio00099',
                res['values']['folders'][0]['web_url'],
            )
            self.assertIn(
                'v=validatepermission',
                res['values']['folders'][0]['web_url'],
            )
            self.assertTrue(res['values']['empty_reason'])
            self.assertFalse(folder.last_check_date)
            self.assertEqual(folder.state, 'active')
        finally:
            main_ctrl.request = orig_request
