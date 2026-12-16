# -*- coding: utf-8 -*-
# Copyright 2026 Moval Agroingeniería
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl.html).

import cgi

from odoo import api, fields, models
from odoo.tools import ustr


class ExternalDocumentImportLogLine(models.Model):
    """Per-folder outcome line of an external document import run."""

    _name = 'external.document.import.log.line'
    _description = 'External Document Import Log Line'
    _order = 'id asc'

    log_id = fields.Many2one(
        'external.document.import.log',
        string='Import Log',
        required=True,
        ondelete='cascade',
        index=True,
        readonly=True,
    )
    connection_id = fields.Many2one(
        'external.document.connection',
        string='Connection',
        related='log_id.connection_id',
        store=True,
        readonly=True,
    )
    company_id = fields.Many2one(
        'res.company',
        string='Company',
        related='log_id.company_id',
        store=True,
        readonly=True,
    )
    folder_code = fields.Char(
        string='Folder Code',
        required=True,
        index=True,
        readonly=True,
    )
    external_item_id = fields.Char(
        string='External Item ID',
        readonly=True,
    )
    matched_record_ids = fields.Char(
        string='Record IDs',
        readonly=True,
    )
    matched_code = fields.Char(
        string='Matched Code',
        readonly=True,
    )
    result = fields.Selection(
        selection=[
            ('linked', 'Linked'),
            ('already_linked', 'Already Linked'),
            ('excluded', 'Excluded'),
            ('no_partner', 'No Match'),
            ('collision', 'Collision'),
            ('special', 'Special Code'),
            ('reassignment_blocked', 'Reassignment Blocked'),
            ('error', 'Error'),
        ],
        string='Result',
        required=True,
        index=True,
        readonly=True,
    )
    reason = fields.Char(
        string='Reason',
        readonly=True,
    )
    web_url = fields.Char(
        string='External Folder URL',
        compute='_compute_web_url',
    )
    folder_link_html = fields.Html(
        string='External Folder Link',
        compute='_compute_web_url',
        sanitize=False,
    )

    @api.depends(
        'connection_id',
        'connection_id.auth_method',
        'connection_id.shared_link',
        'connection_id.cid',
        'connection_id.drive_id',
        'connection_id.root_path',
        'external_item_id',
        'folder_code',
    )
    def _compute_web_url(self):
        folder_model = self.env['external.document.folder']
        for record in self:
            url = False
            conn_sudo = (
                record.connection_id.sudo() if record.connection_id else False
            )
            root_path = (
                ustr(conn_sudo.root_path or '').strip('/')
                if conn_sudo else u''
            )
            folder_code = ustr(record.folder_code or '').strip('/')
            root_leaf = root_path.split('/')[-1] if root_path else u''
            display_path = (
                u'{}/{}'.format(root_leaf, folder_code)
                if root_leaf and folder_code
                else folder_code
            )
            if conn_sudo and conn_sudo.auth_method == 'badger':
                if (conn_sudo.shared_link and
                        (conn_sudo.cid or conn_sudo.drive_id) and
                        (record.external_item_id or folder_code)):
                    rel_path = (
                        u'{}/{}'.format(root_path, folder_code)
                        if root_path and folder_code else False
                    )
                    url = conn_sudo._onedrive_browse_url(
                        relative_path=rel_path,
                        item_id=record.external_item_id,
                        is_folder=True,
                    )
            elif conn_sudo and record.external_item_id:
                existing = folder_model.search([
                    ('connection_id', '=', conn_sudo.id),
                    ('external_item_id', '=', record.external_item_id),
                ], limit=1)
                if existing and existing.effective_web_url:
                    url = existing.effective_web_url
            record.web_url = url
            if url and display_path:
                record.folder_link_html = (
                    u'<a href="{href}" target="_blank" rel="noopener" '
                    u'onclick="event.stopPropagation();">{label}</a>'
                ).format(
                    href=cgi.escape(ustr(url), quote=True),
                    label=cgi.escape(display_path),
                )
            else:
                record.folder_link_html = cgi.escape(display_path) if display_path else False
