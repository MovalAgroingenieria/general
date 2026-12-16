# -*- coding: utf-8 -*-
# Copyright 2026 Moval Agroingeniería
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl.html).

from datetime import datetime
import logging
try:
    from urllib.parse import quote
except ImportError:
    from urllib import quote

import requests
import werkzeug.utils
import werkzeug.wrappers

from odoo import fields, http, _
from odoo.exceptions import AccessError, ValidationError
from odoo.http import request
from odoo.tools import ustr

_logger = logging.getLogger(__name__)

MANAGER_GROUP = 'moval_external_documents.group_ext_doc_manager'
USER_GROUP = 'moval_external_documents.group_ext_doc_user'

VIEWABLE_EXT_MIMES = {
    '.pdf': 'application/pdf',
    '.jpg': 'image/jpeg',
    '.jpeg': 'image/jpeg',
    '.png': 'image/png',
    '.gif': 'image/gif',
    '.webp': 'image/webp',
    '.bmp': 'image/bmp',
    '.txt': 'text/plain; charset=utf-8',
}

VIEWABLE_MIMES = (
    'application/pdf',
    'image/jpeg',
    'image/jpg',
    'image/png',
    'image/gif',
    'image/webp',
    'image/bmp',
    'text/plain',
)


def _is_natively_viewable(mimetype, filename):
    """Return True if the file can be previewed inline in a browser."""
    mime_base = (mimetype or '').split(';', 1)[0].strip().lower()
    fname = (filename or '').lower()
    return (
        mime_base in VIEWABLE_MIMES or
        any(fname.endswith(ext) for ext in VIEWABLE_EXT_MIMES)
    )


def _resolve_content_type(upstream_ct, mimetype, filename):
    """Resolve the Content-Type header for inline browser preview."""
    resolved = (upstream_ct or '').strip()
    upstream_base = resolved.split(';', 1)[0].strip().lower()
    if not upstream_base or upstream_base in (
        'application/octet-stream', 'binary/octet-stream',
    ):
        mime_base = (mimetype or '').split(';', 1)[0].strip().lower()
        if mime_base in VIEWABLE_MIMES:
            resolved = (
                'text/plain; charset=utf-8'
                if mime_base == 'text/plain' else mime_base
            )
        else:
            fname = (filename or '').lower()
            ext_mime = ''
            for ext, candidate in VIEWABLE_EXT_MIMES.items():
                if fname.endswith(ext):
                    ext_mime = candidate
                    break
            resolved = ext_mime or 'application/octet-stream'
    return resolved


def _build_inline_disposition(filename):
    """Build a safe inline Content-Disposition header value."""
    raw_name = ustr(filename or 'file')
    clean_name = raw_name.replace('"', '').replace('\r', '').replace(
        '\n', ''
    )
    ascii_name = clean_name.encode('ascii', 'ignore').strip() or 'file'
    disp = 'inline; filename="{}"'.format(ascii_name)
    if clean_name != ascii_name.decode('ascii'):
        utf8_name = quote(clean_name.encode('utf-8'), safe='')
        disp = "{}; filename*=UTF-8''{}".format(disp, utf8_name)
    return disp


def _format_file_size(size_bytes):
    """Return a human-readable file size string."""
    res = u'—'
    if size_bytes:
        val = float(int(size_bytes))
        for unit in ('B', 'KB', 'MB', 'GB', 'TB'):
            if abs(val) < 1024.0 or unit == 'TB':
                if unit == 'B':
                    res = '{} {}'.format(int(val), unit)
                else:
                    res = '{:.1f} {}'.format(val, unit)
                break
            val /= 1024.0
    return res


def _mime_icon(mimetype, filename=''):
    """Return a Font Awesome icon class for a MIME type or extension."""
    mime = (mimetype or '').lower()
    fname = (filename or '').lower()
    icon = 'fa-file-o'
    if 'pdf' in mime or fname.endswith('.pdf'):
        icon = 'fa-file-pdf-o'
    elif 'image' in mime or fname.endswith(
        ('.jpg', '.jpeg', '.png', '.gif', '.bmp', '.webp', '.tif', '.tiff')
    ):
        icon = 'fa-file-image-o'
    elif 'video' in mime or fname.endswith(('.mp4', '.avi', '.mov', '.mkv')):
        icon = 'fa-file-video-o'
    elif 'audio' in mime or fname.endswith(('.mp3', '.wav', '.ogg')):
        icon = 'fa-file-audio-o'
    elif ('zip' in mime or 'rar' in mime or 'compress' in mime or
            fname.endswith(('.zip', '.rar', '.7z', '.tar', '.gz'))):
        icon = 'fa-file-archive-o'
    elif ('spreadsheet' in mime or 'excel' in mime or
            fname.endswith(('.xls', '.xlsx', '.ods', '.csv'))):
        icon = 'fa-file-excel-o'
    elif ('word' in mime or 'document' in mime or
            fname.endswith(('.doc', '.docx', '.odt', '.rtf'))):
        icon = 'fa-file-word-o'
    elif 'text' in mime or fname.endswith(('.txt', '.log')):
        icon = 'fa-file-text-o'
    elif ('html' in mime or 'json' in mime or
            fname.endswith(('.url', '.html', '.htm', '.xml', '.json'))):
        icon = 'fa-file-code-o'
    return icon


def _format_datetime(dt_str):
    """Format a datetime string for display."""
    formatted = u'—'
    if dt_str:
        try:
            dt_val = datetime.strptime(dt_str[:19], '%Y-%m-%d %H:%M:%S')
            formatted = dt_val.strftime('%Y-%m-%d %H:%M')
        except (ValueError, TypeError):
            formatted = ustr(dt_str)
    return formatted


class ExternalDocumentController(http.Controller):
    """Controller for external document explorer and file opening."""

    def _build_folder_node(self, folder_rec, seen_ids=None, depth=0):
        """Build a recursive dict describing a folder and its children."""
        if seen_ids is None:
            seen_ids = set()
        seen_ids.add(folder_rec.id)

        subfolder_env = request.env['external.document.folder']
        file_env = request.env['external.document.file']

        subfolders = []
        if depth < 5 and folder_rec.external_item_id:
            children = subfolder_env.search([
                ('parent_folder_id', '=', folder_rec.external_item_id),
                ('connection_id', '=', folder_rec.connection_id.id),
                ('id', 'not in', list(seen_ids)),
            ], order='origin_code')
            for child in children:
                subfolders.append(
                    self._build_folder_node(child, seen_ids, depth + 1)
                )

        files = file_env.search([
            ('folder_id', '=', folder_rec.id),
        ], order='name')
        state_labels = {
            'active': _('Active'),
            'available': _('Available'),
            'missing': _('Missing'),
            'error': _('Error'),
        }
        file_items = []
        for doc in files:
            file_items.append({
                'id': doc.id,
                'name': doc.name,
                'external_item_id': doc.external_item_id,
                'mimetype': doc.mimetype or '',
                'mime_icon': _mime_icon(doc.mimetype, doc.name),
                'file_size': doc.file_size or 0,
                'formatted_size': _format_file_size(doc.file_size),
                'web_url': doc.effective_web_url or '',
                'external_modified_date': _format_datetime(
                    doc.external_modified_date
                ),
                'state': doc.state,
                'state_label': state_labels.get(doc.state, doc.state),
            })

        return {
            'id': folder_rec.id,
            'name': folder_rec.origin_code,
            'external_item_id': folder_rec.external_item_id,
            'web_url': folder_rec.effective_web_url or '',
            'state': folder_rec.state,
            'state_label': state_labels.get(
                folder_rec.state, folder_rec.state
            ),
            'file_count': len(file_items),
            'folder_count': len(subfolders),
            'subfolders': subfolders,
            'files': file_items,
        }

    def _resolve_download_url(self, conn_sudo, folder, file_rec):
        """Resolve and validate the pre-signed Graph download URL."""
        download_url = False
        drive_id = folder.external_drive_id or (
            conn_sudo.drive_id if conn_sudo else False
        )
        if (conn_sudo and conn_sudo.auth_method in ('badger', 'oauth') and
                drive_id and file_rec.external_item_id):
            raw_url = conn_sudo._get_file_download_url(
                drive_id,
                file_rec.external_item_id,
            )
            if raw_url:
                try:
                    download_url = conn_sudo._validate_web_url(raw_url)
                except ValidationError:
                    download_url = False
        return download_url

    def _resolve_badger_viewer_url(self, conn_sudo, folder, file_rec):
        """Build the OneDrive web viewer URL for a file in Badger mode."""
        viewer_url = False
        if (conn_sudo and conn_sudo.auth_method == 'badger' and
                conn_sudo.shared_link and
                (conn_sudo.cid or conn_sudo.drive_id)):
            browse_path = file_rec.browse_path or ''
            if not browse_path and file_rec.name:
                folder_path = folder.browse_path or ''
                if (not folder_path and conn_sudo.root_path and
                        folder.origin_code):
                    folder_path = u'{}/{}'.format(
                        conn_sudo.root_path.rstrip('/'),
                        folder.origin_code.lstrip('/'),
                    )
                if folder_path:
                    browse_path = u'{}/{}'.format(
                        folder_path.rstrip('/'),
                        file_rec.name.lstrip('/'),
                    )
            if file_rec.external_item_id or browse_path:
                try:
                    candidate = conn_sudo._onedrive_browse_url(
                        relative_path=browse_path,
                        item_id=file_rec.external_item_id,
                        is_folder=False,
                    )
                    if candidate:
                        viewer_url = conn_sudo._validate_web_url(candidate)
                except Exception:
                    viewer_url = False
        if not viewer_url and conn_sudo and file_rec.effective_web_url:
            try:
                viewer_url = conn_sudo._validate_web_url(
                    file_rec.effective_web_url
                )
            except ValidationError:
                viewer_url = False
        return viewer_url

    def _stream_inline_response(self, download_url, file_rec):
        """Stream an inline preview response in memory without disk I/O."""
        response = False
        upstream = False
        try:
            upstream = requests.get(
                download_url,
                stream=True,
                timeout=(10, 60),
            )
            upstream.raise_for_status()
            content_type = _resolve_content_type(
                upstream.headers.get('Content-Type'),
                file_rec.mimetype,
                file_rec.name,
            )
            headers = [
                ('Content-Type', content_type),
                (
                    'Content-Disposition',
                    _build_inline_disposition(file_rec.name),
                ),
                ('X-Content-Type-Options', 'nosniff'),
            ]

            def _chunk_generator():
                try:
                    for chunk in upstream.iter_content(chunk_size=8192):
                        if chunk:
                            yield chunk
                finally:
                    upstream.close()

            response = werkzeug.wrappers.Response(
                _chunk_generator(),
                status=200,
                headers=headers,
                direct_passthrough=True,
            )
        except Exception as exc:
            if upstream:
                try:
                    upstream.close()
                except Exception:
                    pass
            _logger.warning(
                'Inline streaming failed for file %s: %s',
                file_rec.id,
                ustr(exc),
            )
            response = False
        return response

    @http.route(
        '/moval_external_documents/file/<int:file_id>/open',
        type='http',
        auth='user',
        methods=['GET'],
        sitemap=False,
    )
    def file_open(self, file_id, **kwargs):
        """Mixed preview strategy for external files without disk storage.

        1. ``?download=1`` -> 302 redirect to Graph download URL.
        2. Natively viewable (PDF, images, txt) -> inline chunked stream.
        3. Non-viewable or streaming failure -> Badger OneDrive web viewer
           (or download URL in OAuth mode / fallback).
        """
        result = request.not_found()
        file_env = request.env['external.document.file']
        file_rec = file_env.browse(file_id)
        try:
            file_env.check_access_rights('read')
            if file_rec.exists():
                file_rec.check_access_rule('read')
                folder = file_rec.folder_id
                conn_sudo = (
                    folder.connection_id.sudo()
                    if folder.connection_id else False
                )
                download_url = False
                download_checked = False
                want_download = str(kwargs.get('download', '')) == '1'
                if want_download:
                    download_checked = True
                    download_url = self._resolve_download_url(
                        conn_sudo, folder, file_rec
                    )
                    if download_url:
                        result = werkzeug.utils.redirect(download_url, 302)
                elif _is_natively_viewable(
                    file_rec.mimetype, file_rec.name
                ):
                    download_checked = True
                    download_url = self._resolve_download_url(
                        conn_sudo, folder, file_rec
                    )
                    if download_url:
                        streamed = self._stream_inline_response(
                            download_url, file_rec
                        )
                        if streamed:
                            result = streamed

                if not isinstance(result, werkzeug.wrappers.Response):
                    fallback_url = False
                    if conn_sudo and conn_sudo.auth_method == 'badger':
                        fallback_url = self._resolve_badger_viewer_url(
                            conn_sudo, folder, file_rec
                        )
                        if not fallback_url:
                            if not download_checked:
                                download_url = self._resolve_download_url(
                                    conn_sudo, folder, file_rec
                                )
                            fallback_url = download_url
                    else:
                        if not download_checked:
                            download_url = self._resolve_download_url(
                                conn_sudo, folder, file_rec
                            )
                        fallback_url = download_url
                        if (not fallback_url and conn_sudo and
                                file_rec.effective_web_url):
                            try:
                                fallback_url = conn_sudo._validate_web_url(
                                    file_rec.effective_web_url
                                )
                            except ValidationError:
                                fallback_url = False
                    if fallback_url:
                        result = werkzeug.utils.redirect(fallback_url, 302)
        except AccessError:
            result = request.not_found()
        return result

    def _folders_need_auto_sync(self, folders):
        """Return True if any folder lacks last_check_date or is > 60s old."""
        needs = False
        now_utc = datetime.utcnow()
        for folder_rec in folders:
            if not folder_rec.last_check_date:
                needs = True
                break
            try:
                last_dt = datetime.strptime(
                    folder_rec.last_check_date[:19], '%Y-%m-%d %H:%M:%S'
                )
                if (now_utc - last_dt).total_seconds() > 60:
                    needs = True
                    break
            except (ValueError, TypeError):
                needs = True
                break
        return needs

    @http.route(
        '/moval_external_documents/tree/<int:folder_id>',
        type='http',
        auth='user',
        methods=['GET'],
        sitemap=False,
    )
    def tree_visual(self, folder_id, **kwargs):
        """Render a read-only tree visual for a single folder."""
        result = request.not_found()
        folder_env = request.env['external.document.folder']
        folder_rec = folder_env.browse(folder_id)
        try:
            folder_env.check_access_rights('read')
            if folder_rec.exists():
                folder_rec.check_access_rule('read')
                node = self._build_folder_node(folder_rec)
                empty_reason = False
                if not node['subfolders'] and not node['files']:
                    if not folder_rec.last_check_date:
                        empty_reason = _(
                            'This folder has never been synchronized. '
                            'Click "Sync Folders" to load its contents.'
                        )
                    elif folder_rec.state == 'error':
                        empty_reason = _(
                            'The last synchronization failed. '
                            'Click "Sync Folders" to retry.'
                        )
                is_manager = request.env.user.has_group(MANAGER_GROUP)
                needs_auto_sync = (
                    is_manager and self._folders_need_auto_sync(folder_rec)
                )
                result = request.render(
                    'moval_external_documents.tree_visual_template',
                    {
                        'folders': [node],
                        'sync_url': (
                            '/moval_external_documents/sync/%d' % folder_id
                        ),
                        'is_manager': is_manager,
                        'last_check_date': folder_rec.last_check_date or False,
                        'needs_auto_sync': needs_auto_sync,
                        'empty_reason': empty_reason,
                        'syncing_label': _('Syncing...'),
                        'synced_label': _('Synced'),
                    },
                )
        except AccessError:
            result = request.not_found()
        return result

    @http.route(
        '/moval_external_documents/partner/<int:partner_id>/tree',
        type='http',
        auth='user',
        methods=['GET'],
        sitemap=False,
    )
    def partner_tree_visual(self, partner_id, **kwargs):
        """Render a read-only multi-folder tree visual for a partner."""
        result = request.not_found()
        if request.env.user.has_group(USER_GROUP):
            partner_env = request.env['res.partner'].with_context(
                active_test=False
            )
            partner_rec = partner_env.browse(partner_id)
            folder_env = request.env['external.document.folder']
            try:
                partner_env.check_access_rights('read')
                folder_env.check_access_rights('read')
                if partner_rec.exists():
                    partner_rec.check_access_rule('read')
                    folders = folder_env.search([
                        ('res_model', '=', 'res.partner'),
                        ('res_id', '=', partner_id),
                    ], order='origin_code')
                    nodes = [self._build_folder_node(f) for f in folders]
                    empty_reason = False
                    for folder_rec in folders:
                        if not folder_rec.last_check_date:
                            empty_reason = _(
                                'One or more folders have never been '
                                'synchronized. Click "Sync Folders" to '
                                'load their contents.'
                            )
                            break
                        elif folder_rec.state == 'error':
                            empty_reason = _(
                                'The last synchronization failed for one '
                                'or more folders. Click "Sync Folders" '
                                'to retry.'
                            )
                            break
                    is_manager = request.env.user.has_group(MANAGER_GROUP)
                    needs_auto_sync = (
                        is_manager and self._folders_need_auto_sync(folders)
                    )
                    result = request.render(
                        'moval_external_documents.tree_visual_template',
                        {
                            'folders': nodes,
                            'sync_url': (
                                '/moval_external_documents/partner/%d/sync'
                                % partner_id
                            ),
                            'is_manager': is_manager,
                            'last_check_date': (
                                folders[0].last_check_date if folders else False
                            ),
                            'needs_auto_sync': needs_auto_sync,
                            'empty_reason': empty_reason,
                            'syncing_label': _('Syncing...'),
                            'synced_label': _('Synced'),
                        },
                    )
            except AccessError:
                result = request.not_found()
        return result

    def _sync_single_folder(self, folder_rec):
        """Sync one folder using its connection credentials."""
        conn = folder_rec.connection_id
        token = conn._microsoft_get_access_token()
        if token:
            folder_rec._microsoft_graph_refresh(token)
            res = {'success': True}
        else:
            res = {'success': False, 'error': 'No valid access token.'}
        return res

    @http.route(
        '/moval_external_documents/sync/<int:folder_id>',
        type='json',
        auth='user',
    )
    def sync_folder(self, folder_id, **kwargs):
        """Synchronize a folder from the external provider."""
        response = {'success': False, 'error': 'Access denied.'}
        if request.env.user.has_group(MANAGER_GROUP):
            folder_env = request.env['external.document.folder']
            folder_rec = folder_env.browse(folder_id)
            try:
                folder_env.check_access_rights('write')
                if not folder_rec.exists():
                    response = {'success': False, 'error': 'Folder not found.'}
                else:
                    folder_rec.check_access_rule('write')
                    response = self._sync_single_folder(folder_rec)
            except AccessError:
                response = {'success': False, 'error': 'Access denied.'}
            except Exception as exc:
                _logger.error(
                    'Sync error for folder %s: %s', folder_id, ustr(exc)
                )
                response = {'success': False, 'error': ustr(exc)}
        return response

    @http.route(
        '/moval_external_documents/partner/<int:partner_id>/sync',
        type='json',
        auth='user',
    )
    def sync_partner(self, partner_id, **kwargs):
        """Synchronize all linked folders for a partner."""
        response = {'success': False, 'error': 'Access denied.'}
        if request.env.user.has_group(MANAGER_GROUP):
            partner_env = request.env['res.partner'].with_context(
                active_test=False
            )
            partner_rec = partner_env.browse(partner_id)
            folder_env = request.env['external.document.folder']
            try:
                partner_env.check_access_rights('read')
                folder_env.check_access_rights('write')
                if not partner_rec.exists():
                    response = {
                        'success': False,
                        'error': 'Partner not found.',
                    }
                else:
                    partner_rec.check_access_rule('read')
                    folders = folder_env.search([
                        ('res_model', '=', 'res.partner'),
                        ('res_id', '=', partner_id),
                    ])
                    for folder_rec in folders:
                        folder_rec.check_access_rule('write')
                        res = self._sync_single_folder(folder_rec)
                        if not res.get('success'):
                            response = res
                            break
                    else:
                        response = {'success': True}
            except AccessError:
                response = {'success': False, 'error': 'Access denied.'}
            except Exception as exc:
                _logger.error(
                    'Sync error for partner %s: %s', partner_id, ustr(exc)
                )
                response = {'success': False, 'error': ustr(exc)}
        return response
