# -*- coding: utf-8 -*-
# Copyright 2026 Moval Agroingeniería
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl.html).

import logging

from odoo import api, fields, models, _
from odoo.exceptions import AccessError

_logger = logging.getLogger(__name__)


class ResPartner(models.Model):
    """Extend res.partner with external document linkage."""

    _inherit = 'res.partner'

    folder_ids = fields.Many2many(
        'external.document.folder',
        string='External Folders',
        compute='_compute_folder_ids',
        help='External document folders linked to this partner.',
    )

    external_file_ids = fields.Many2many(
        'external.document.file',
        string='External Files',
        compute='_compute_external_file_ids',
        help='External files linked through folders to this partner.',
    )

    document_count = fields.Integer(
        string='Total Documents',
        compute='_compute_document_count',
        help='Total number of external documents linked to this partner.',
    )

    folder_count = fields.Integer(
        string='Total Folders',
        compute='_compute_folder_count',
        help='Total number of external folders linked to this partner.',
    )

    ext_doc_explorer_html = fields.Html(
        string='Document Explorer',
        compute='_compute_ext_doc_explorer_html',
        sanitize=False,
        help='Embedded HTML tree explorer for partner external folders.',
    )

    def _compute_folder_ids(self):
        for record in self:
            folders = self.env['external.document.folder']
            if self.env.user.has_group(
                    'moval_external_documents.group_ext_doc_user'):
                folders = folders.search([
                    ('res_model', '=', 'res.partner'),
                    ('res_id', '=', record.id),
                ])
            record.folder_ids = folders

    def _compute_external_file_ids(self):
        """Compute the set of files linked through folders."""
        for record in self:
            files = self.env['external.document.file']
            if self.env.user.has_group(
                    'moval_external_documents.group_ext_doc_user'):
                files = files.search([
                    ('folder_id', 'in', record.folder_ids.ids),
                ])
            record.external_file_ids = files

    def _compute_document_count(self):
        """Compute total document count."""
        for record in self:
            record.document_count = len(record.external_file_ids)

    def _compute_folder_count(self):
        """Compute total folder count."""
        for record in self:
            record.folder_count = len(record.folder_ids)

    def _compute_ext_doc_explorer_html(self):
        """Render iframe container pointing to the partner tree explorer."""
        for record in self:
            html_val = False
            if (record.id and str(record.id).isdigit() and
                    self.env.user.has_group(
                        'moval_external_documents.group_ext_doc_user')):
                html_val = (
                    '<iframe name="ext_doc_iframe" '
                    'src="/moval_external_documents/partner/%s/tree" '
                    'style="width: 100%%; height: 560px; border: 0; '
                    'border-radius: 4px;"></iframe>'
                ) % int(record.id)
            record.ext_doc_explorer_html = html_val

    @api.multi
    def action_refresh_external_documents(self):
        """Trigger refresh of external documents for this partner."""
        self.ensure_one()
        if not self.env.user.has_group(
                'moval_external_documents.group_ext_doc_manager'):
            raise AccessError(
                _('Only document managers can refresh documents.')
            )
        for folder in self.folder_ids:
            folder.action_refresh()
        return {'type': 'ir.actions.client', 'tag': 'reload'}

    @api.multi
    def action_open_external_folders(self):
        """Open the list of external folders for this partner."""
        self.ensure_one()
        folders = self.folder_ids
        return {
            'name': _('External Folders'),
            'type': 'ir.actions.act_window',
            'res_model': 'external.document.folder',
            'view_mode': 'tree,form',
            'domain': [('id', 'in', folders.ids)],
            'context': {
                'default_res_model': 'res.partner',
                'default_res_id': self.id,
            },
            'help': _(
                'No external folders linked. Link one manually or run the '
                'import wizard.'
            ),
        }

    @api.multi
    def action_open_external_files(self):
        """Open the list of external files for this partner."""
        self.ensure_one()
        files = self.external_file_ids
        first_folder = (
            self.folder_ids and self.folder_ids[0].id or False
        )
        return {
            'name': _('External Files'),
            'type': 'ir.actions.act_window',
            'res_model': 'external.document.file',
            'view_mode': 'tree,form',
            'domain': [('id', 'in', files.ids)],
            'context': {
                'default_folder_id': first_folder,
            },
            'help': _(
                'No external files linked. Run the import wizard to link '
                'folders and files.'
            ),
        }

    @api.multi
    def action_sync_external_folders(self):
        """Trigger auto-sync of external folders for this partner.

        Iterates over linked folders and refreshes each one via the
        Microsoft Graph API. Reloads the page on success.
        """
        self.ensure_one()
        if not self.env.user.has_group(
                'moval_external_documents.group_ext_doc_manager'):
            raise AccessError(
                _('Only document managers can sync folders.')
            )
        for folder in self.folder_ids:
            try:
                folder.action_refresh()
            except Exception:
                _logger.warning(
                    'Sync error for folder %s', folder.origin_code,
                )
        return {'type': 'ir.actions.client', 'tag': 'reload'}
