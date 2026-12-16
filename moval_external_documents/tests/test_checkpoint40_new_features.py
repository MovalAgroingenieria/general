# -*- coding: utf-8 -*-
# Copyright 2026 Moval Agroingeniería
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl.html).

from datetime import datetime, timedelta

from odoo.addons.moval_external_documents.controllers import main as main_ctrl
from odoo.tests import common


class _FakeTreeRequest(object):
    """Minimal request stub for controller tests."""

    def __init__(self, env):
        self.env = env

    def render(self, template, values):
        return {'template': template, 'values': values}

    def not_found(self):
        return '404'


class TestCheckpoint40NewFeatures(common.TransactionCase):
    """Validate res_active, cron priority, auto-sync, and downloadUrl."""

    def _make_conn(self, state='confirmed', cid=False):
        return self.env['external.document.connection'].create({
            'name': 'C40 Conn',
            'auth_method': 'badger',
            'state': state,
            'shared_link': 'https://onedrive.live.com/?id=root123',
            'drive_id': '949121E43D952CCB',
            'root_folder_id': '949121E43D952CCB!93072',
            'cid': cid,
            'badger_token': 'c40-token',
            'badger_token_expires_at': (
                datetime.utcnow() + timedelta(hours=1)
            ).strftime('%Y-%m-%d %H:%M:%S'),
        })

    def _make_partner(self, active=True, name='Test Partner C40'):
        return self.env['res.partner'].create({
            'name': name,
            'email': 'c40@example.com',
            'customer': True,
            'active': active,
        })

    def _make_folder(self, partner, conn, origin_code='F-C40-001',
                     last_check_date=False):
        return self.env['external.document.folder'].create({
            'origin_code': origin_code,
            'res_model': 'res.partner',
            'res_id': partner.id,
            'connection_id': conn.id,
            'external_drive_id': '949121E43D952CCB',
            'external_item_id': 'ITEM-%s' % origin_code,
            'state': 'active',
            'last_check_date': last_check_date,
        })

    def test_res_active_true_when_partner_active(self):
        """Active partner -> res_active=True, res_record_state='active'."""
        partner = self._make_partner(active=True)
        conn = self._make_conn()
        folder = self._make_folder(partner, conn)
        self.assertTrue(folder.res_active)
        self.assertEqual(folder.res_record_state, 'active')

    def test_res_active_false_when_partner_inactive(self):
        """Inactive partner -> res_active=False, res_record_state='archived'."""
        partner = self._make_partner(active=False)
        conn = self._make_conn()
        folder = self._make_folder(partner, conn)
        self.assertFalse(folder.res_active)
        self.assertEqual(folder.res_record_state, 'archived')

    def test_res_active_true_when_non_active_model(self):
        """Model without active field -> res_active=True by default."""
        conn = self._make_conn()
        folder = self.env['external.document.folder'].create({
            'origin_code': 'F-C40-NOACT',
            'res_model': 'ir.model',
            'res_id': 1,
            'connection_id': conn.id,
            'external_drive_id': 'DRV002',
            'external_item_id': 'ITEM-NOACT',
            'state': 'active',
        })
        self.assertTrue(folder.res_active)
        self.assertEqual(folder.res_record_state, 'active')

    def test_cron_picks_active_first(self):
        """Phase 1 picks new active folders before archived ones."""
        existing = self.env['external.document.connection'].search([
            ('state', '=', 'confirmed'),
        ])
        if existing:
            existing.write({'state': 'draft'})

        conn = self._make_conn(state='confirmed')
        archived_partner = self._make_partner(
            active=False, name='Archived Partner C40'
        )
        active_partner = self._make_partner(
            active=True, name='Active Partner C40'
        )
        archived_folder = self._make_folder(
            archived_partner, conn, origin_code='F-ARCH',
            last_check_date=False,
        )
        active_folder = self._make_folder(
            active_partner, conn, origin_code='F-ACT',
            last_check_date=False,
        )

        sync_order = []
        folder_cls = archived_folder.__class__
        conn_cls = conn.__class__
        orig_refresh = folder_cls._microsoft_graph_refresh
        orig_token = conn_cls._microsoft_get_access_token

        def mock_token(self_c):
            return 'fake-token'

        def mock_sync(self_rec, token):
            sync_order.append(self_rec.origin_code)
            self_rec.write({
                'last_check_date': datetime.utcnow().strftime(
                    '%Y-%m-%d %H:%M:%S'
                ),
                'state': 'active',
            })
            return True

        try:
            conn_cls._microsoft_get_access_token = mock_token
            folder_cls._microsoft_graph_refresh = mock_sync
            self.env['external.document.folder']._cron_sync_external_folders(
                batch_size=10,
            )
        finally:
            conn_cls._microsoft_get_access_token = orig_token
            folder_cls._microsoft_graph_refresh = orig_refresh

        self.assertEqual(sync_order[:2], ['F-ACT', 'F-ARCH'])

    def test_partner_tree_visual_and_auto_sync_flag(self):
        """partner_tree_visual flags needs_auto_sync when any folder stale."""
        partner = self._make_partner(active=True)
        conn = self._make_conn()
        recent_dt = datetime.utcnow().strftime('%Y-%m-%d %H:%M:%S')
        self._make_folder(
            partner, conn, origin_code='F-RECENT', last_check_date=recent_dt
        )
        self._make_folder(
            partner, conn, origin_code='F-STALE', last_check_date=False
        )
        ctrl = main_ctrl.ExternalDocumentController()
        orig_req = main_ctrl.request
        try:
            main_ctrl.request = _FakeTreeRequest(self.env)
            res = ctrl.partner_tree_visual(partner.id)
            self.assertTrue(res['values']['needs_auto_sync'])
            sync_res = ctrl.sync_partner(partner.id)
            # Only verify access/loop runs cleanly when no folders fail
            self.assertIn('success', sync_res)
        finally:
            main_ctrl.request = orig_req

    def test_get_file_download_url_badger_uses_drive_id_when_cid_empty(self):
        """_get_file_download_url uses Badger personal endpoint without TypeError."""
        conn = self._make_conn(cid=False)
        seen = []
        conn_cls = conn.__class__
        orig_req = conn_cls._microsoft_graph_request

        def mock_graph_req(self_c, endpoint, params=None):
            seen.append(endpoint)
            self_c._badger_url(endpoint)
            return {
                '@content.downloadUrl': 'https://download.example.com/ok.pdf'
            }

        try:
            conn_cls._microsoft_graph_request = mock_graph_req
            dl = conn._get_file_download_url(
                '949121E43D952CCB', '949121E43D952CCB!108007'
            )
        finally:
            conn_cls._microsoft_graph_request = orig_req

        self.assertEqual(dl, 'https://download.example.com/ok.pdf')
        self.assertTrue(seen)
        self.assertIn(
            '/personal/949121E43D952CCB/_api/v2.0/drives/'
            '949121E43D952CCB/items/949121E43D952CCB%21108007',
            seen[0],
        )

    def test_file_link_html_renders_readable_path(self):
        """file_link_html renders a safe clickable link with readable path."""
        partner = self._make_partner(active=True)
        conn = self._make_conn()
        conn.write({'root_path': u'DOCUMENTACION SOCIOS'})
        folder = self._make_folder(partner, conn, origin_code='SOCIO00001')
        file_rec = self.env['external.document.file'].create({
            'folder_id': folder.id,
            'external_item_id': 'ITEM-FILE-HTML-1',
            'name': u'Escritura_Castaño.pdf',
            'mimetype': 'application/pdf',
            'state': 'available',
        })
        html = file_rec.file_link_html
        self.assertTrue(html)
        self.assertIn(
            '/moval_external_documents/file/%d/open' % file_rec.id, html
        )
        self.assertIn(
            u'DOCUMENTACION SOCIOS/SOCIO00001/Escritura_Castaño.pdf', html
        )
