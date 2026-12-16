# -*- coding: utf-8 -*-
# Copyright 2026 Moval Agroingeniería
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl.html).

from odoo import api, fields, models, _


class ExternalDocumentImportLog(models.Model):
    """Persistent log of an external folder discovery and matching run."""

    _name = 'external.document.import.log'
    _description = 'External Document Import Log'
    _order = 'execution_date desc, id desc'

    name = fields.Char(
        string='Reference',
        required=True,
        readonly=True,
    )
    connection_id = fields.Many2one(
        'external.document.connection',
        string='Connection',
        required=True,
        ondelete='cascade',
        readonly=True,
        index=True,
    )
    company_id = fields.Many2one(
        'res.company',
        string='Company',
        related='connection_id.company_id',
        store=True,
        readonly=True,
    )
    user_id = fields.Many2one(
        'res.users',
        string='User',
        default=lambda self: self.env.user,
        readonly=True,
    )
    execution_date = fields.Datetime(
        string='Execution Date',
        default=fields.Datetime.now,
        required=True,
        readonly=True,
    )
    state = fields.Selection(
        selection=[
            ('paused', 'Paused'),
            ('done', 'Completed'),
            ('error', 'Error'),
        ],
        string='Status',
        default='done',
        readonly=True,
    )
    total_count = fields.Integer(
        string='Total Evaluated',
        readonly=True,
    )
    linked_count = fields.Integer(
        string='Linked',
        readonly=True,
    )
    already_linked_count = fields.Integer(
        string='Already Linked',
        readonly=True,
    )
    excluded_count = fields.Integer(
        string='Excluded',
        readonly=True,
    )
    no_match_count = fields.Integer(
        string='No Match',
        readonly=True,
    )
    collision_count = fields.Integer(
        string='Collisions',
        readonly=True,
    )
    special_count = fields.Integer(
        string='Special Codes',
        readonly=True,
    )
    blocked_count = fields.Integer(
        string='Reassignment Blocked',
        readonly=True,
    )
    error_count = fields.Integer(
        string='Errors',
        readonly=True,
    )
    exception_count = fields.Integer(
        string='Exceptions to Review',
        compute='_compute_exception_count',
        store=True,
    )
    report_file = fields.Binary(
        string='Report File (CSV)',
        attachment=True,
        readonly=True,
    )
    report_filename = fields.Char(
        string='Report Filename',
        readonly=True,
    )
    summary_log = fields.Text(
        string='Execution Log',
        readonly=True,
    )
    line_ids = fields.One2many(
        'external.document.import.log.line',
        'log_id',
        string='Detail Lines',
        readonly=True,
    )
    exception_line_ids = fields.One2many(
        'external.document.import.log.line',
        'log_id',
        string='Exceptions to Review',
        domain=[
            ('result', 'in', [
                'no_partner',
                'collision',
                'special',
                'reassignment_blocked',
                'error',
            ]),
        ],
        readonly=True,
    )
    excluded_line_ids = fields.One2many(
        'external.document.import.log.line',
        'log_id',
        string='Excluded Folders',
        domain=[('result', '=', 'excluded')],
        readonly=True,
    )

    @api.depends(
        'no_match_count',
        'collision_count',
        'special_count',
        'blocked_count',
        'error_count',
    )
    def _compute_exception_count(self):
        for record in self:
            record.exception_count = (
                (record.no_match_count or 0) +
                (record.collision_count or 0) +
                (record.special_count or 0) +
                (record.blocked_count or 0) +
                (record.error_count or 0)
            )

    @api.multi
    def action_view_exceptions(self):
        """Open detail lines filtered to exceptions, grouped by result."""
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Import Exceptions'),
            'res_model': 'external.document.import.log.line',
            'view_mode': 'tree',
            'domain': [
                ('log_id', '=', self.id),
                ('result', 'in', [
                    'no_partner',
                    'collision',
                    'special',
                    'reassignment_blocked',
                    'error',
                ]),
            ],
            'context': {
                'search_default_filter_exceptions': 1,
                'search_default_group_by_result': 1,
            },
        }

    @api.multi
    def action_view_excluded(self):
        """Open excluded detail lines for this import run."""
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Excluded Folders'),
            'res_model': 'external.document.import.log.line',
            'view_mode': 'tree',
            'domain': [
                ('log_id', '=', self.id),
                ('result', '=', 'excluded'),
            ],
        }

    @api.multi
    def action_view_linked(self):
        """Open linked detail lines for this import run."""
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Linked Folders'),
            'res_model': 'external.document.import.log.line',
            'view_mode': 'tree',
            'domain': [
                ('log_id', '=', self.id),
                ('result', 'in', ['linked', 'already_linked']),
            ],
            'context': {'search_default_group_by_result': 1},
        }

    @api.multi
    def action_view_all_lines(self):
        """Open all detail lines grouped by result category."""
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Import Detail Lines'),
            'res_model': 'external.document.import.log.line',
            'view_mode': 'tree',
            'domain': [('log_id', '=', self.id)],
            'context': {'search_default_group_by_result': 1},
        }
