# -*- coding: utf-8 -*-
# Copyright 2026 Moval Agroingeniería
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl.html).

import cgi

from odoo import api, fields, models, _
from odoo.exceptions import ValidationError
from odoo.tools import ustr


class ExternalDocumentFile(models.Model):
    """Metadata for a file stored in an external provider."""

    _name = 'external.document.file'
    _description = 'External Document File'
    _rec_name = 'name'

    _sql_constraints = [
        (
            'unique_folder_item',
            'UNIQUE(folder_id, external_item_id)',
            'This file is already linked to this folder.',
        ),
    ]

    folder_id = fields.Many2one(
        'external.document.folder',
        string='Folder',
        required=True,
        ondelete='cascade',
        index=True,
        help='The external folder this file belongs to.',
    )

    external_item_id = fields.Char(
        string='External Item ID',
        required=True,
        help='The unique identifier of the file in the external provider.',
    )

    name = fields.Char(
        string='File Name',
        required=True,
        help='The name of the file as stored in the external provider.',
    )

    web_url = fields.Char(
        string='Web URL',
        help='Direct link to open the file in the external provider.',
    )

    browse_path = fields.Char(
        string='Browse Path',
        readonly=True,
        copy=False,
        help='Relative path from the shared library root to this file. '
             'Used to build the OneDrive browse URL in Badger mode.',
    )

    effective_web_url = fields.Char(
        string='Effective Web URL',
        compute='_compute_effective_web_url',
        readonly=True,
        help='Computed URL that always includes the dynamic redeem token '
             'for Badger connections.',
    )

    file_size = fields.Integer(
        string='File Size (bytes)',
        help='Size of the file in bytes.',
    )

    external_modified_date = fields.Datetime(
        string='Last Modified',
        help='The last modification date in the external provider.',
    )

    mimetype = fields.Char(
        string='MIME Type',
        help='The MIME type of the file (e.g., application/pdf).',
    )

    state = fields.Selection(
        selection=[
            ('available', 'Available'),
            ('missing', 'Missing'),
            ('error', 'Error'),
        ],
        string='Status',
        default='available',
        help='Whether the file is accessible.',
    )

    file_link_html = fields.Html(
        string='External File Link',
        compute='_compute_file_link_html',
        sanitize=False,
        help='Clickable link displaying the readable OneDrive file path.',
    )

    @api.depends(
        'browse_path',
        'web_url',
        'folder_id',
        'folder_id.browse_path',
        'folder_id.origin_code',
        'folder_id.connection_id',
        'folder_id.connection_id.auth_method',
        'folder_id.connection_id.shared_link',
        'folder_id.connection_id.drive_id',
        'folder_id.connection_id.root_path',
        'name',
    )
    def _compute_effective_web_url(self):
        """Compute effective web URL without HTTP calls.

        For Badger connections, build the share-authorised OneDrive browse
        URL via ``connection._onedrive_browse_url()`` using
        ``browse_path`` (or derived from folder/connection root_path).
        Never fall back to the misleading legacy ``web_url``.
        """
        conn_model = self.env['external.document.connection']
        for record in self:
            effective_url = False
            folder = record.folder_id
            conn_sudo = (
                folder.connection_id.sudo() if folder.connection_id else False
            )
            if conn_sudo and conn_sudo.auth_method == 'badger':
                if (conn_sudo.shared_link and
                        (conn_sudo.cid or conn_sudo.drive_id)):
                    browse_path = record.browse_path or ''
                    if not browse_path and record.name:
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
                                record.name.lstrip('/'),
                            )
                    if record.external_item_id or browse_path:
                        effective_url = conn_sudo._onedrive_browse_url(
                            relative_path=browse_path,
                            item_id=record.external_item_id,
                            is_folder=False,
                        )
            elif record.web_url:
                try:
                    effective_url = conn_model._validate_web_url(
                        record.web_url
                    )
                except ValidationError:
                    effective_url = False
            record.effective_web_url = effective_url

    @api.depends(
        'effective_web_url',
        'name',
        'browse_path',
        'folder_id',
        'folder_id.origin_code',
        'folder_id.connection_id',
        'folder_id.connection_id.root_path',
    )
    def _compute_file_link_html(self):
        for record in self:
            folder = record.folder_id
            conn_sudo = (
                folder.connection_id.sudo()
                if folder and folder.connection_id else False
            )
            root_path = (
                ustr(conn_sudo.root_path or '').strip('/')
                if conn_sudo else u''
            )
            root_leaf = root_path.split('/')[-1] if root_path else u''
            folder_code = ustr(folder.origin_code or '').strip('/') if folder else u''
            fname = ustr(record.name or '').strip('/')
            parts = [p for p in (root_leaf, folder_code, fname) if p]
            label = u'/'.join(parts)
            href = False
            if record.id and str(record.id).isdigit():
                href = u'/moval_external_documents/file/%d/open' % int(record.id)
            elif record.effective_web_url:
                href = ustr(record.effective_web_url)
            if href and label:
                record.file_link_html = (
                    u'<a href="{href}" target="_blank" '
                    u'onclick="event.stopPropagation();">{label}</a>'
                ).format(
                    href=cgi.escape(href, quote=True),
                    label=cgi.escape(label),
                )
            else:
                record.file_link_html = (
                    cgi.escape(label) if label else False
                )

    @api.multi
    def name_get(self):
        """Return a human-readable name for the file."""
        result = []
        for record in self:
            display_name = u'{} ({} bytes)'.format(
                record.name,
                record.file_size or 0,
            )
            result.append((record.id, display_name))
        return result

    @api.multi
    def action_open_preview(self):
        """Open the file via the unified mixed-preview controller endpoint."""
        self.ensure_one()
        self.check_access_rights('read')
        self.check_access_rule('read')
        return {
            'type': 'ir.actions.act_url',
            'url': '/moval_external_documents/file/%d/open' % self.id,
            'target': 'new',
        }

    @api.multi
    def action_open_web(self):
        """Open the file in the external provider without login.

        Resolves the temporary pre-signed ``@microsoft.graph.downloadUrl``
        first for both OAuth and Badger connections. In Badger mode,
        falls back to ``_onedrive_browse_url`` via ``browse_path``.
        """
        self.ensure_one()
        self.check_access_rights('read')
        self.check_access_rule('read')
        conn_model = self.env['external.document.connection']
        folder = self.folder_id
        conn_sudo = (
            folder.connection_id.sudo() if folder.connection_id else False
        )
        action_url = False

        drive_id = folder.external_drive_id or (
            conn_sudo.drive_id if conn_sudo else False
        )
        if (conn_sudo and conn_sudo.auth_method in ('badger', 'oauth') and
                drive_id):
            download_url = conn_sudo._get_file_download_url(
                drive_id, self.external_item_id,
            )
            if download_url:
                try:
                    action_url = conn_model._validate_web_url(download_url)
                except ValidationError:
                    action_url = False

        if not action_url and conn_sudo and conn_sudo.auth_method == 'badger':
            if conn_sudo.shared_link and (conn_sudo.cid or conn_sudo.drive_id):
                browse_path = self.browse_path or ''
                if not browse_path and self.name:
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
                            self.name.lstrip('/'),
                        )
                if self.external_item_id or browse_path:
                    action_url = conn_sudo._onedrive_browse_url(
                        relative_path=browse_path,
                        item_id=self.external_item_id,
                        is_folder=False,
                    )
        elif not action_url and self.web_url:
            try:
                action_url = conn_model._validate_web_url(self.web_url)
            except ValidationError:
                action_url = False

        if not action_url:
            raise ValidationError(
                _('No valid URL available for this external file.')
            )
        return {
            'type': 'ir.actions.act_url',
            'url': action_url,
            'target': 'new',
        }
