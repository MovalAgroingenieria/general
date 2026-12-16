# -*- coding: utf-8 -*-
# Copyright 2026 Moval Agroingeniería
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl.html).

import cgi
import logging

from odoo import api, fields, models, _
from odoo.exceptions import ValidationError
from odoo.tools import ustr

_logger = logging.getLogger(__name__)


class ExternalDocumentFolder(models.Model):
    """Link between an external folder and an Odoo record."""

    _name = 'external.document.folder'
    _description = 'External Document Folder'
    _rec_name = 'origin_code'
    _inherit = ['mail.thread']
    _order = 'res_name, origin_code'

    _sql_constraints = [
        (
            'unique_connection_item',
            'UNIQUE(connection_id, external_item_id, res_model, res_id)',
            'This external folder is already linked to this record.',
        ),
    ]

    connection_id = fields.Many2one(
        'external.document.connection',
        string='Connection',
        required=True,
        ondelete='cascade',
        index=True,
        help='The connection used to access this external folder.',
    )

    external_drive_id = fields.Char(
        string='External Drive ID',
        help='The drive identifier in the external provider.',
    )

    external_item_id = fields.Char(
        string='External Item ID',
        required=True,
        help='The unique identifier of the folder in the external provider.',
    )

    parent_folder_id = fields.Char(
        string='Parent Folder ID',
        help='The parent folder ID in the external provider.',
    )

    origin_code = fields.Char(
        string='Origin Code',
        required=True,
        help='The original folder name/code from the external provider.',
    )

    res_model = fields.Char(
        string='Referenced Document Model',
        required=True,
        index=True,
        help='The Odoo model this folder is linked to.',
    )

    res_id = fields.Integer(
        string='Referenced Document ID',
        required=True,
        index=True,
        help='The ID of the record in the referenced model.',
    )

    res_active = fields.Boolean(
        string='Active',
        store=True,
        compute='_compute_res_active',
        default=True,
        help='Whether the linked Odoo record is active.',
    )

    res_record_state = fields.Selection(
        [('active', 'Active'), ('archived', 'Archived')],
        string='Record Status',
        store=True,
        compute='_compute_res_record_state',
        help='State of the linked Odoo record.',
    )

    res_name = fields.Char(
        string='Referenced Document Name',
        compute='_compute_res_name',
        store=True,
        help='Name of the linked Odoo record.',
    )

    name = fields.Char(
        string='Folder Name',
        compute='_compute_name',
        store=True,
        help='Human-readable folder name.',
    )

    web_url = fields.Char(
        string='Web URL',
        help='Direct link to open the folder in the external provider.',
    )

    browse_path = fields.Char(
        string='Browse Path',
        readonly=True,
        copy=False,
        help='Relative path from the shared library root to this folder. '
             'Used to build the OneDrive browse URL in Badger mode.',
    )

    effective_web_url = fields.Char(
        string='Effective Web URL',
        compute='_compute_effective_web_url',
        help='Web URL enriched with Badger authentication parameters.',
    )

    folder_link_html = fields.Html(
        string='External Folder Link',
        compute='_compute_folder_link_html',
        sanitize=False,
        help='Clickable link displaying the readable OneDrive folder path.',
    )

    ext_doc_explorer_html = fields.Html(
        string='Document Explorer',
        compute='_compute_ext_doc_explorer_html',
        sanitize=False,
        help='Embedded HTML tree explorer for this folder.',
    )

    folder_count = fields.Integer(
        string='Sub-folders Count',
        compute='_compute_folder_count',
        help='Number of direct sub-folders.',
    )

    file_count = fields.Integer(
        string='Files Count',
        compute='_compute_file_count',
        help='Number of direct files.',
    )

    total_file_size = fields.Float(
        string='Total File Size (bytes)',
        compute='_compute_total_size',
        help='Sum of all direct file sizes.',
    )

    last_check_date = fields.Datetime(
        string='Last Check Date',
        help='Last date when the folder was synced with the provider.',
    )

    state = fields.Selection(
        selection=[
            ('active', 'Active'),
            ('missing', 'Missing'),
            ('error', 'Error'),
        ],
        string='Status',
        default='active',
        help='Whether the external folder is accessible.',
    )

    partner_id = fields.Many2one(
        'res.partner',
        string='Partner',
        compute='_compute_partner_id',
        inverse='_inverse_partner_id',
        help='The partner this folder is linked to.',
    )

    company_id = fields.Many2one(
        'res.company',
        string='Company',
        default=lambda self: self.env.user.company_id,
    )

    file_ids = fields.One2many(
        'external.document.file',
        'folder_id',
        string='Files',
        help='Files stored in this external folder.',
    )

    @api.depends('res_model', 'res_id')
    def _compute_res_name(self):
        """Compute the name of the linked Odoo record."""
        for record in self:
            res_name = _('N/A')
            if record.res_model and record.res_id:
                try:
                    model = self.env[record.res_model]
                    rec = model.browse(record.res_id)
                    if rec.exists():
                        res_name = rec.display_name
                except Exception:
                    res_name = _('N/A')
            record.res_name = res_name

    @api.depends('origin_code')
    def _compute_name(self):
        """Compute the folder display name."""
        for record in self:
            record.name = record.origin_code

    @api.depends(
        'browse_path',
        'web_url',
        'connection_id',
        'connection_id.auth_method',
        'connection_id.shared_link',
        'connection_id.drive_id',
        'connection_id.root_path',
        'external_item_id',
        'origin_code',
    )
    def _compute_effective_web_url(self):
        """Compute effective web URL without HTTP calls.

        For Badger connections, build the share-authorised OneDrive browse
        URL via ``connection._onedrive_browse_url()`` using
        ``browse_path`` (or ``root_path`` + ``origin_code``). Never fall
        back to the misleading legacy ``web_url`` or inject tokens into
        ``authkey=``.
        """
        conn_model = self.env['external.document.connection']
        for record in self:
            effective_url = False
            conn_sudo = (
                record.connection_id.sudo() if record.connection_id else False
            )
            if conn_sudo and conn_sudo.auth_method == 'badger':
                if (conn_sudo.shared_link and
                        (conn_sudo.cid or conn_sudo.drive_id)):
                    browse_path = record.browse_path or ''
                    if (not browse_path and conn_sudo.root_path and
                            record.origin_code):
                        browse_path = u'{}/{}'.format(
                            conn_sudo.root_path.rstrip('/'),
                            record.origin_code.lstrip('/'),
                        )
                    if record.external_item_id or browse_path:
                        effective_url = conn_sudo._onedrive_browse_url(
                            relative_path=browse_path,
                            item_id=record.external_item_id,
                            is_folder=True,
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
        'origin_code',
        'browse_path',
        'connection_id',
        'connection_id.root_path',
    )
    def _compute_folder_link_html(self):
        for record in self:
            conn_sudo = (
                record.connection_id.sudo() if record.connection_id else False
            )
            root_path = (
                ustr(conn_sudo.root_path or '').strip('/')
                if conn_sudo else u''
            )
            root_leaf = root_path.split('/')[-1] if root_path else u''
            code = ustr(record.origin_code or '').strip('/')
            label = (
                u'{}/{}'.format(root_leaf, code)
                if root_leaf and code else code
            )
            url = record.effective_web_url
            if url and label:
                record.folder_link_html = (
                    u'<a href="{href}" target="_blank" rel="noopener" '
                    u'onclick="event.stopPropagation();">{label}</a>'
                ).format(
                    href=cgi.escape(ustr(url), quote=True),
                    label=cgi.escape(label),
                )
            else:
                record.folder_link_html = (
                    cgi.escape(label) if label else False
                )

    def _compute_ext_doc_explorer_html(self):
        """Render iframe container pointing to the folder tree controller."""
        for record in self:
            html_val = False
            if record.id and str(record.id).isdigit():
                html_val = (
                    '<iframe name="ext_doc_folder_iframe" '
                    'src="/moval_external_documents/tree/%s" '
                    'style="width: 100%%; height: 560px; border: 0; '
                    'border-radius: 4px;"></iframe>'
                ) % int(record.id)
            record.ext_doc_explorer_html = html_val

    def _compute_folder_count(self):
        """Compute the number of direct sub-folders."""
        for record in self:
            count = self.search_count([
                ('parent_folder_id', '=', record.external_item_id),
                ('connection_id', '=', record.connection_id.id),
            ])
            record.folder_count = count

    @api.depends('file_ids')
    def _compute_file_count(self):
        """Compute the number of direct files."""
        file_model = self.env['external.document.file']
        for record in self:
            count = file_model.search_count([
                ('folder_id', '=', record.id),
            ])
            record.file_count = count

    @api.depends('file_ids', 'file_ids.file_size')
    def _compute_total_size(self):
        """Compute the total size of direct files."""
        file_model = self.env['external.document.file']
        for record in self:
            total = 0.0
            files = file_model.search([('folder_id', '=', record.id)])
            for doc in files:
                total += doc.file_size
            record.total_file_size = total

    @api.depends('res_model', 'res_id')
    def _compute_partner_id(self):
        """Compute the partner if linked to res.partner."""
        for record in self:
            partner = False
            if record.res_model == 'res.partner' and record.res_id:
                partner = self.env['res.partner'].with_context(
                    active_test=False
                ).browse(record.res_id)
            record.partner_id = partner

    @api.depends('res_model', 'res_id')
    def _compute_res_active(self):
        """Read the ``active`` field of the linked record (with active_test
        disabled) and store the result on this folder record."""
        for record in self:
            val = True  # default
            if record.res_model and record.res_id:
                try:
                    target = self.env[record.res_model].with_context(
                        active_test=False
                    ).browse(record.res_id)
                    if target.exists() and 'active' in target._fields:
                        val = bool(target.active)
                except Exception:
                    val = True
            record.res_active = val

    @api.depends('res_active')
    def _compute_res_record_state(self):
        """Translate the boolean ``res_active`` into a human-readable
        selection value."""
        for record in self:
            record.res_record_state = (
                'active' if record.res_active else 'archived'
            )

    def _inverse_partner_id(self):
        """Allow setting partner_id to set res_model/res_id."""
        for record in self:
            if record.partner_id:
                record.res_model = 'res.partner'
                record.res_id = record.partner_id.id

    @api.multi
    def name_get(self):
        """Return a human-readable name for the folder."""
        result = []
        for record in self:
            display_name = u'{} ({})'.format(
                record.origin_code,
                record.res_name or _('Unknown'),
            )
            result.append((record.id, display_name))
        return result

    @api.multi
    def action_open_web(self):
        """Open the folder in the external provider's web interface.

        For Badger connections we build the share-authorised browse URL
        via ``connection._onedrive_browse_url()`` using
        ``external_item_id`` so OneDrive opens the exact subfolder
        without login. For OAuth2 connections, open the internal Odoo
        folder explorer/sync view instead of redirecting to Microsoft
        login.
        """
        self.ensure_one()
        self.check_access_rights('read')
        self.check_access_rule('read')
        conn_model = self.env['external.document.connection']
        conn_sudo = (
            self.connection_id.sudo() if self.connection_id else False
        )
        action = False
        safe_url = False

        if conn_sudo and conn_sudo.auth_method == 'oauth':
            action = {
                'type': 'ir.actions.act_window',
                'name': self.origin_code or _('External Folder'),
                'res_model': 'external.document.folder',
                'res_id': self.id,
                'view_mode': 'form',
                'target': 'current',
            }
        elif conn_sudo and conn_sudo.auth_method == 'badger':
            if conn_sudo.shared_link and (conn_sudo.cid or conn_sudo.drive_id):
                browse_path = self.browse_path or ''
                if (not browse_path and not conn_sudo.root_path and
                        self.env.user.has_group(conn_model.MANAGER_GROUP)):
                    self.connection_id._ensure_root_path()
                if (not browse_path and conn_sudo.root_path and
                        self.origin_code):
                    browse_path = u'{}/{}'.format(
                        conn_sudo.root_path.rstrip('/'),
                        self.origin_code.lstrip('/'),
                    )
                if self.external_item_id or browse_path:
                    safe_url = conn_sudo._onedrive_browse_url(
                        relative_path=browse_path,
                        item_id=self.external_item_id,
                        is_folder=True,
                    )
        elif self.web_url:
            try:
                safe_url = conn_model._validate_web_url(self.web_url)
            except ValidationError:
                safe_url = False

        if not action:
            if not safe_url:
                raise ValidationError(
                    _('No valid URL available for this external folder.')
                )
            action = {
                'type': 'ir.actions.act_url',
                'url': safe_url,
                'target': 'new',
            }
        return action

    @api.multi
    def action_refresh(self):
        """Trigger a refresh of the folder data from the external provider."""
        self.ensure_one()
        self.connection_id._check_manager()
        success = True
        try:
            with self.env.cr.savepoint():
                token = self.connection_id._microsoft_get_access_token()
                if not token:
                    raise ValidationError(
                        _('No valid access token available.')
                    )
                self._microsoft_graph_refresh(token)
        except Exception as exc:
            self.env.clear()
            success = False
            err_msg = ustr(exc)
            self.write({'state': 'error'})
            self.connection_id.write({'last_error': err_msg})
            _logger.error(
                'Error refreshing folder %s: %s',
                self.origin_code, err_msg,
            )
        return success

    @api.multi
    def action_sync_folder(self):
        """Synchronize all children of this folder (recursive)."""
        self.ensure_one()
        self.connection_id._check_manager()
        token = self.connection_id._microsoft_get_access_token()
        if not token:
            raise ValidationError(_('No valid access token available.'))
        self._microsoft_graph_sync_children(
            token, self.external_item_id, depth=0
        )
        self.write({
            'last_check_date': fields.Datetime.now(),
            'state': 'active',
        })
        return True

    @api.multi
    def _microsoft_graph_refresh(self, token):
        """Refresh folder metadata and direct children from Graph."""
        self.ensure_one()
        self._microsoft_graph_sync_children(
            token, self.external_item_id, depth=0
        )
        self.write({
            'last_check_date': fields.Datetime.now(),
            'state': 'active',
        })
        return True

    @api.multi
    def action_sync_selected(self):
        """Sync strictly the selected folders from the list view."""
        self.env['external.document.connection']._check_manager()
        folders = self.exists()
        stopped = False

        for folder in folders:
            if stopped:
                break
            try:
                with self.env.cr.savepoint():
                    conn = folder.connection_id
                    conn._check_manager()
                    token = conn._microsoft_get_access_token()
                    if not token:
                        raise ValidationError(
                            _('No valid access token available.')
                        )
                    folder._microsoft_graph_refresh(token)
            except Exception as exc:
                self.env.clear()
                err_msg = ustr(exc)
                _logger.warning(
                    'Mass sync error for folder %s: %s',
                    folder.origin_code, err_msg,
                )
                folder.write({'state': 'error'})
                if '429' in err_msg or 'rate limit' in err_msg.lower():
                    _logger.warning(
                        'OneDrive rate limit (429) detected. '
                        'Stopping mass sync.'
                    )
                    stopped = True
                    break
        return {'type': 'ir.actions.client', 'tag': 'reload'}

    @api.model
    def _cron_sync_external_folders(self, batch_size=25):
        """Batch-sync external folders in priority order.

        Processes folders from confirmed connections in bounded batches
        using three phases:

        1. Folders with ``last_check_date=False`` and ``res_active=True``
           (new folders for active records — highest priority).
        2. Folders with ``last_check_date=False`` and ``res_active=False``
           (new folders for archived records).
        3. Folders with ``last_check_date`` set, ordered by
           ``last_check_date ASC`` prioritising ``res_active=True``.

        Each folder runs inside its own savepoint with ``env.clear()`` on
        failure; stops immediately on HTTP 429 rate-limit responses.
        """
        batch_limit = max(1, int(batch_size or 25))
        folders = []

        # Phase 1: new folders for active records
        p1 = self.search([
            ('connection_id.state', '=', 'confirmed'),
            ('last_check_date', '=', False),
            ('res_active', '=', True),
        ], order='id ASC', limit=batch_limit)
        folders.extend(list(p1))
        remaining = batch_limit - len(folders)

        # Phase 2: new folders for archived records
        if remaining > 0:
            p2 = self.search([
                ('connection_id.state', '=', 'confirmed'),
                ('last_check_date', '=', False),
                ('res_active', '=', False),
            ], order='id ASC', limit=remaining)
            folders.extend(list(p2))
            remaining -= len(p2)

        # Phase 3: existing folders ordered by last_check_date ASC,
        # prioritising active records
        if remaining > 0:
            p3a = self.search([
                ('connection_id.state', '=', 'confirmed'),
                ('last_check_date', '!=', False),
                ('res_active', '=', True),
            ], order='last_check_date ASC, id ASC', limit=remaining)
            folders.extend(list(p3a))
            remaining -= len(p3a)
            if remaining > 0:
                p3b = self.search([
                    ('connection_id.state', '=', 'confirmed'),
                    ('last_check_date', '!=', False),
                    ('res_active', '=', False),
                ], order='last_check_date ASC, id ASC', limit=remaining)
                folders.extend(list(p3b))

        stopped = False
        for folder in folders:
            if stopped:
                break
            if not folder.exists():
                continue
            try:
                with self.env.cr.savepoint():
                    conn = folder.connection_id
                    token = conn._microsoft_get_access_token()
                    if not token:
                        raise ValidationError(
                            _('No valid access token available.')
                        )
                    folder._microsoft_graph_refresh(token)
            except Exception as exc:
                self.env.clear()
                err_msg = ustr(exc)
                _logger.warning(
                    'Batch sync error for folder %s: %s',
                    folder.origin_code, err_msg,
                )
                folder.write({'state': 'error'})
                if '429' in err_msg or 'rate limit' in err_msg.lower():
                    _logger.warning(
                        'OneDrive rate limit (429) detected. '
                        'Stopping batch sync.'
                    )
                    stopped = True
                    break
        return True

    @api.multi
    def _microsoft_graph_sync_children(
            self, token, folder_id, depth=0, seen_file_ids=None,
            current_browse_path=None):
        """Recursively sync children of a folder in read-only mode."""
        self.ensure_one()
        conn = self.connection_id
        if seen_file_ids is None:
            seen_file_ids = set()
        if depth > 10:
            _logger.warning(
                'Max sync depth reached for folder %s', folder_id
            )
        else:
            if (depth == 0 and conn.auth_method == 'badger' and
                    not conn.root_path):
                conn._ensure_root_path()
            if current_browse_path is None:
                if conn.auth_method == 'badger' and conn.shared_link:
                    if self.browse_path:
                        current_browse_path = self.browse_path
                    elif conn.root_path and self.origin_code:
                        current_browse_path = u'{}/{}'.format(
                            conn.root_path.rstrip('/'),
                            self.origin_code.lstrip('/'),
                        )
                        self.write({'browse_path': current_browse_path})

            drive_id = self.external_drive_id or conn.drive_id
            cid_val = conn.cid or drive_id
            if conn.auth_method == 'badger' and cid_val:
                endpoint = (
                    '/personal/{}/_api/v2.0/drives/{}/items/{}/children'
                    .format(
                        conn._graph_segment(cid_val),
                        conn._graph_segment(drive_id),
                        conn._graph_segment(folder_id),
                    )
                )
            else:
                endpoint = '/drives/{}/items/{}/children'.format(
                    conn._graph_segment(drive_id),
                    conn._graph_segment(folder_id),
                )
            try:
                items = conn._microsoft_graph_collection(
                    endpoint,
                    params={'$select': conn.METADATA_FIELDS, '$top': '200'},
                )
            except Exception:
                if not (conn.auth_method == 'badger' and conn.shared_link):
                    raise
                fallback_cid = conn.cid
                try:
                    token = conn._badger_get_access_token()
                    redeem_item = conn._badger_redeem_share(token)
                    if not fallback_cid and redeem_item:
                        pp = (
                            (redeem_item.get('parentReference') or {}).get(
                                'path'
                            ) or ''
                        )
                        if '/users/' in pp:
                            fallback_cid = pp.split('/users/', 1)[1].split(
                                '/'
                            )[0]
                except Exception:
                    fallback_cid = fallback_cid or cid_val
                fallback_cid = fallback_cid or cid_val
                if fallback_cid and not conn.cid:
                    try:
                        conn.sudo().write({'cid': fallback_cid})
                    except Exception:
                        pass
                fallback_endpoint = (
                    '/personal/{}/_api/v2.0/drives/{}/items/{}/children'
                    .format(
                        conn._graph_segment(fallback_cid),
                        conn._graph_segment(drive_id),
                        conn._graph_segment(folder_id),
                    )
                )
                items = conn._microsoft_graph_collection(
                    fallback_endpoint,
                    params={'$select': conn.METADATA_FIELDS, '$top': '200'},
                )
            file_model = self.env['external.document.file']
            for item in items:
                item_id = item.get('id')
                if not item_id:
                    continue
                if item.get('file') is not None:
                    seen_file_ids.add(item_id)
                    raw_dt = item.get('lastModifiedDateTime') or ''
                    mod_dt = False
                    if (isinstance(raw_dt, (str, type(u''))) and
                            len(raw_dt) >= 19):
                        mod_dt = raw_dt[:19].replace('T', ' ')
                    web_url = item.get('webUrl') or False
                    if web_url:
                        conn._validate_web_url(web_url)
                    mime = (item.get('file') or {}).get('mimeType') or False
                    vals = {
                        'folder_id': self.id,
                        'external_item_id': item_id,
                        'name': item.get('name') or item_id,
                        'web_url': web_url,
                        'file_size': int(item.get('size') or 0),
                        'external_modified_date': mod_dt,
                        'mimetype': mime,
                        'state': 'available',
                    }
                    if (conn.auth_method == 'badger' and conn.shared_link and
                            current_browse_path):
                        file_name = item.get('name') or item_id
                        vals['browse_path'] = u'{}/{}'.format(
                            ustr(current_browse_path).rstrip('/'),
                            ustr(file_name).lstrip('/'),
                        )
                    existing = file_model.search([
                        ('folder_id', '=', self.id),
                        ('external_item_id', '=', item_id),
                    ], limit=1)
                    if existing:
                        existing.write(vals)
                    else:
                        file_model.create(vals)
                elif item.get('folder') is not None and depth < 5:
                    sub_browse_path = None
                    if (conn.auth_method == 'badger' and conn.shared_link and
                            current_browse_path):
                        sub_folder_name = item.get('name') or item_id
                        sub_browse_path = u'{}/{}'.format(
                            ustr(current_browse_path).rstrip('/'),
                            ustr(sub_folder_name).lstrip('/'),
                        )
                        child_folder = self.search([
                            ('connection_id', '=', conn.id),
                            ('external_item_id', '=', item_id),
                        ], limit=1)
                        if child_folder and not child_folder.browse_path:
                            child_folder.write({
                                'browse_path': sub_browse_path,
                            })
                    self._microsoft_graph_sync_children(
                        token, item_id, depth=depth + 1,
                        seen_file_ids=seen_file_ids,
                        current_browse_path=sub_browse_path,
                    )
            if depth == 0:
                excluded = list(seen_file_ids) or ['__none__']
                stale_files = file_model.search([
                    ('folder_id', '=', self.id),
                    ('external_item_id', 'not in', excluded),
                    ('state', '=', 'available'),
                ])
                if stale_files:
                    stale_files.write({'state': 'missing'})
        return True
