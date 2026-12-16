# -*- coding: utf-8 -*-
# Copyright 2026 Moval Agroingeniería
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl.html).

from datetime import datetime, timedelta

import requests
import werkzeug.exceptions

from odoo import http
from odoo.addons.moval_external_documents.controllers import main as main_ctrl
from odoo.tests import common


class _FakeRequest(object):
    """Minimal request stub for direct controller unit tests."""

    def __init__(self, env):
        self.env = env
        self.endpoint = None

    def not_found(self):
        return werkzeug.exceptions.NotFound()


class _FakeUpstreamResponse(object):
    """Streaming requests.Response stub tracking close()."""

    def __init__(self, chunks, status_code=200, headers=None):
        self._chunks = chunks
        self.status_code = status_code
        self.headers = headers or {}
        self.closed = False

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError('HTTP %s' % self.status_code)

    def iter_content(self, chunk_size=8192):
        for chunk in self._chunks:
            yield chunk

    def close(self):
        self.closed = True


class TestCheckpoint34FileOpen(common.TransactionCase):
    """Validate the mixed preview strategy in file_open."""

    def _make_conn(self, auth_method='badger', extra=None):
        defaults = {
            'name': 'C34 %s conn' % auth_method,
            'auth_method': auth_method,
            'drive_id': '949121E43D952CCB',
            'root_folder_id': '949121E43D952CCB!93072',
            'root_path': 'SOCIOS',
        }
        if auth_method == 'badger':
            defaults.update({
                'shared_link': 'https://onedrive.live.com/?id=root123',
                'badger_token': 'c34-token',
                'badger_token_expires_at': (
                    datetime.utcnow() + timedelta(hours=1)
                ).strftime('%Y-%m-%d %H:%M:%S'),
            })
        else:
            defaults.update({
                'access_token': 'oauth-token',
                'token_expires_at': (
                    datetime.utcnow() + timedelta(hours=1)
                ).strftime('%Y-%m-%d %H:%M:%S'),
            })
        if extra:
            defaults.update(extra)
        return self.env['external.document.connection'].create(defaults)

    def _make_folder(self, connection, origin_code='Socio00001'):
        partner = self.env['res.partner'].create({
            'name': 'C34 test partner',
        })
        return self.env['external.document.folder'].create({
            'connection_id': connection.id,
            'origin_code': origin_code,
            'external_item_id': 'item-%s' % origin_code,
            'res_model': 'res.partner',
            'res_id': partner.id,
            'web_url': 'https://onedrive.live.com/?cid=9491&id=sub1',
        })

    def _make_file(self, folder, name='DNI.pdf', mimetype='application/pdf'):
        return self.env['external.document.file'].create({
            'name': name,
            'folder_id': folder.id,
            'external_item_id': 'file-%s' % name,
            'mimetype': mimetype,
            'file_size': 1024,
            'browse_path': 'SOCIOS/SOCIO00001/%s' % name,
        })

    def test_pdf_inline_streaming(self):
        """PDF files stream inline (200 + Content-Disposition: inline)."""
        conn = self._make_conn('badger')
        folder = self._make_folder(conn)
        file_rec = self._make_file(
            folder, name='DNI_test.pdf', mimetype='application/pdf',
        )
        ctrl = main_ctrl.ExternalDocumentController()
        upstream = _FakeUpstreamResponse(
            [b'%PDF-1.4 ', b'test-body'],
            status_code=200,
            headers={'Content-Type': 'application/pdf'},
        )
        signed_url = 'https://download.example.com/signed.pdf?sig=1'

        fake_req = _FakeRequest(self.env)
        orig_req = main_ctrl.request
        orig_get = main_ctrl.requests.get
        orig_dl = conn.__class__._get_file_download_url
        http._request_stack.push(fake_req)
        try:
            main_ctrl.request = fake_req
            main_ctrl.requests.get = lambda *a, **kw: upstream
            conn.__class__._get_file_download_url = (
                lambda self_c, d, i: signed_url
            )
            res = ctrl.file_open(file_rec.id)
            self.assertEqual(res.status_code, 200)
            self.assertEqual(
                res.headers.get('Content-Type'), 'application/pdf',
            )
            self.assertIn(
                'inline; filename="DNI_test.pdf"',
                res.headers.get('Content-Disposition', ''),
            )
            self.assertEqual(
                res.headers.get('X-Content-Type-Options'), 'nosniff',
            )
            body = b''.join(res.response)
            self.assertEqual(body, b'%PDF-1.4 test-body')
            self.assertTrue(upstream.closed)
        finally:
            http._request_stack.pop()
            main_ctrl.request = orig_req
            main_ctrl.requests.get = orig_get
            conn.__class__._get_file_download_url = orig_dl

    def test_empty_mimetype_extension_and_streaming_fallback(self):
        """Empty MIME detects .jpg inline; stream failure falls back to 302."""
        conn = self._make_conn('badger')
        folder = self._make_folder(conn)
        file_rec = self._make_file(
            folder, name='plano.jpg', mimetype=False,
        )
        ctrl = main_ctrl.ExternalDocumentController()
        upstream = _FakeUpstreamResponse(
            [b'img-bytes'],
            status_code=200,
            headers={'Content-Type': 'application/octet-stream'},
        )
        signed_url = 'https://download.example.com/plano.jpg?sig=2'

        fake_req = _FakeRequest(self.env)
        orig_req = main_ctrl.request
        orig_get = main_ctrl.requests.get
        orig_dl = conn.__class__._get_file_download_url
        http._request_stack.push(fake_req)
        try:
            main_ctrl.request = fake_req
            main_ctrl.requests.get = lambda *a, **kw: upstream
            conn.__class__._get_file_download_url = (
                lambda self_c, d, i: signed_url
            )
            res = ctrl.file_open(file_rec.id)
            self.assertEqual(res.status_code, 200)
            self.assertEqual(res.headers.get('Content-Type'), 'image/jpeg')
            self.assertIn('inline;', res.headers.get('Content-Disposition'))
            b''.join(res.response)
            self.assertTrue(upstream.closed)

            def _raise_stream(*a, **kw):
                raise requests.RequestException('upstream timeout')

            main_ctrl.requests.get = _raise_stream
            fallback_res = ctrl.file_open(file_rec.id)
            self.assertEqual(fallback_res.status_code, 302)
            loc = fallback_res.headers.get('Location', '')
            self.assertIn('onedrive.live.com', loc)
            self.assertIn('id=file-plano.jpg', loc)
            self.assertNotIn('ithint=folder', loc)
        finally:
            http._request_stack.pop()
            main_ctrl.request = orig_req
            main_ctrl.requests.get = orig_get
            conn.__class__._get_file_download_url = orig_dl

    def test_docx_badger_redirect(self):
        """.docx in Badger mode redirects (302) to OneDrive web viewer."""
        conn = self._make_conn('badger')
        folder = self._make_folder(conn)
        docx_mime = (
            'application/vnd.openxmlformats-officedocument.'
            'wordprocessingml.document'
        )
        file_rec = self._make_file(
            folder, name='mandato.docx', mimetype=docx_mime,
        )
        ctrl = main_ctrl.ExternalDocumentController()
        signed_url = 'https://download.example.com/mandato.docx?sig=3'

        fake_req = _FakeRequest(self.env)
        orig_req = main_ctrl.request
        orig_dl = conn.__class__._get_file_download_url
        http._request_stack.push(fake_req)
        try:
            main_ctrl.request = fake_req
            conn.__class__._get_file_download_url = (
                lambda self_c, d, i: signed_url
            )
            res = ctrl.file_open(file_rec.id)
            self.assertEqual(res.status_code, 302)
            loc = res.headers.get('Location', '')
            self.assertIn('onedrive.live.com', loc)
            self.assertIn('id=file-mandato.docx', loc)
            self.assertIn('v=validatepermission', loc)
            self.assertNotIn('ithint=folder', loc)
            self.assertNotEqual(loc, signed_url)
        finally:
            http._request_stack.pop()
            main_ctrl.request = orig_req
            conn.__class__._get_file_download_url = orig_dl

    def test_download_param_redirect(self):
        """?download=1 redirects (302) directly to Graph downloadUrl."""
        conn = self._make_conn('badger')
        folder = self._make_folder(conn)
        file_rec = self._make_file(
            folder, name='test.pdf', mimetype='application/pdf',
        )
        ctrl = main_ctrl.ExternalDocumentController()
        signed_url = 'https://download.example.com/test.pdf?sig=4'

        fake_req = _FakeRequest(self.env)
        orig_req = main_ctrl.request
        orig_dl = conn.__class__._get_file_download_url
        http._request_stack.push(fake_req)
        try:
            main_ctrl.request = fake_req
            conn.__class__._get_file_download_url = (
                lambda self_c, d, i: signed_url
            )
            res = ctrl.file_open(file_rec.id, download='1')
            self.assertEqual(res.status_code, 302)
            self.assertEqual(res.headers.get('Location'), signed_url)
        finally:
            http._request_stack.pop()
            main_ctrl.request = orig_req
            conn.__class__._get_file_download_url = orig_dl

    def test_oauth_non_viewable_redirect(self):
        """Non-viewable files in OAuth mode redirect (302) to downloadUrl."""
        conn = self._make_conn('oauth')
        folder = self._make_folder(conn)
        xlsx_mime = (
            'application/vnd.openxmlformats-officedocument.'
            'spreadsheetml.sheet'
        )
        file_rec = self._make_file(
            folder, name='cuotas.xlsx', mimetype=xlsx_mime,
        )
        ctrl = main_ctrl.ExternalDocumentController()
        signed_url = 'https://graph.example.com/cuotas.xlsx?sig=5'

        fake_req = _FakeRequest(self.env)
        orig_req = main_ctrl.request
        orig_dl = conn.__class__._get_file_download_url
        http._request_stack.push(fake_req)
        try:
            main_ctrl.request = fake_req
            conn.__class__._get_file_download_url = (
                lambda self_c, d, i: signed_url
            )
            res = ctrl.file_open(file_rec.id)
            self.assertEqual(res.status_code, 302)
            self.assertEqual(res.headers.get('Location'), signed_url)
        finally:
            http._request_stack.pop()
            main_ctrl.request = orig_req
            conn.__class__._get_file_download_url = orig_dl
