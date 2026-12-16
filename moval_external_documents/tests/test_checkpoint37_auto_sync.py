# -*- coding: utf-8 -*-
# Copyright 2026 Moval Agroingeniería
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl.html).

from datetime import datetime, timedelta

from odoo.exceptions import AccessError
from odoo.tests import common


class TestCheckpoint37AutoSync(common.TransactionCase):
    """Validate auto-sync button behavior on res.partner."""

    def _make_user(self, login, group_xml_id):
        return self.env['res.users'].with_context(
            no_reset_password=True
        ).create({
            'name': login,
            'login': login,
            'groups_id': [(6, 0, [self.env.ref(group_xml_id).id])],
            'company_id': self.env.user.company_id.id,
            'company_ids': [(6, 0, self.env.user.company_ids.ids)],
        })

    def _make_partner(self, **vals):
        return self.env['res.partner'].create({
            'name': vals.get('name', 'Test Partner Sync'),
            'email': vals.get('email', 'sync-test@example.com'),
            'customer': True,
        })

    def _make_folder(self, partner, conn, **vals):
        origin = vals.get('origin_code', 'F-SYNC-001')
        return self.env['external.document.folder'].create({
            'origin_code': origin,
            'res_model': 'res.partner',
            'res_id': partner.id,
            'connection_id': conn.id,
            'external_drive_id': vals.get('external_drive_id', 'DRV001'),
            'external_item_id': vals.get(
                'external_item_id', 'ITEM-%s' % origin
            ),
            'state': vals.get('state', 'active'),
            'last_check_date': vals.get(
                'last_check_date', '2026-12-15 10:00:00'
            ),
        })

    def _make_conn(self, state='confirmed'):
        return self.env['external.document.connection'].create({
            'name': 'C37 Conn',
            'auth_method': 'badger',
            'state': state,
            'shared_link': 'https://onedrive.live.com/?id=root123',
            'drive_id': '949121E43D952CCB',
            'badger_token': 'test-badger',
            'badger_token_expires_at': (
                datetime.utcnow() + timedelta(hours=1)
            ).strftime('%Y-%m-%d %H:%M:%S'),
        })

    def test_sync_requires_manager_group(self):
        """Non-manager users cannot trigger sync."""
        partner = self._make_partner()
        reader = self._make_user(
            'c37-reader', 'moval_external_documents.group_ext_doc_user'
        )
        with self.assertRaises(AccessError):
            partner.sudo(reader).action_sync_external_folders()

    def test_sync_calls_action_refresh_on_folders(self):
        """Sync iterates over linked folders and calls action_refresh."""
        partner = self._make_partner()
        conn = self._make_conn()
        folder = self._make_folder(partner, conn)
        manager = self._make_user(
            'c37-mgr-1', 'moval_external_documents.group_ext_doc_manager'
        )

        refresh_calls = []
        folder_cls = folder.__class__
        orig_refresh = folder_cls.action_refresh

        def mock_refresh(self_rec):
            refresh_calls.append(self_rec.id)
            return True

        try:
            folder_cls.action_refresh = mock_refresh
            result = partner.sudo(manager).action_sync_external_folders()
        finally:
            folder_cls.action_refresh = orig_refresh

        self.assertEqual(refresh_calls, [folder.id])
        self.assertEqual(result['type'], 'ir.actions.client')
        self.assertEqual(result['tag'], 'reload')

    def test_sync_skips_folders_with_refresh_errors(self):
        """Sync continues on other folders when one raises an exception."""
        partner = self._make_partner()
        conn = self._make_conn()
        good_folder = self._make_folder(
            partner, conn, origin_code='F-GOOD'
        )
        bad_folder = self._make_folder(
            partner, conn, origin_code='F-BAD'
        )
        manager = self._make_user(
            'c37-mgr-2', 'moval_external_documents.group_ext_doc_manager'
        )

        refresh_calls = []
        folder_cls = bad_folder.__class__
        orig_refresh = folder_cls.action_refresh

        def mock_refresh(self_rec):
            refresh_calls.append(self_rec.id)
            if self_rec.origin_code == 'F-BAD':
                raise RuntimeError('API unreachable')
            return True

        try:
            folder_cls.action_refresh = mock_refresh
            result = partner.sudo(manager).action_sync_external_folders()
        finally:
            folder_cls.action_refresh = orig_refresh

        self.assertIn(good_folder.id, refresh_calls)
        self.assertIn(bad_folder.id, refresh_calls)
        self.assertEqual(result['type'], 'ir.actions.client')
        self.assertEqual(result['tag'], 'reload')

    def test_sync_no_folders_returns_reload(self):
        """Sync with zero linked folders still returns reload action."""
        partner = self._make_partner()
        manager = self._make_user(
            'c37-mgr-3', 'moval_external_documents.group_ext_doc_manager'
        )
        result = partner.sudo(manager).action_sync_external_folders()
        self.assertEqual(result['type'], 'ir.actions.client')
        self.assertEqual(result['tag'], 'reload')
