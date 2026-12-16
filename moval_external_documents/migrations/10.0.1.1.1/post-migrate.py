# -*- coding: utf-8 -*-
# Copyright 2026 Moval Agroingeniería
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl.html).

"""Migration: backfill browse_path on existing folders and files."""

from odoo import SUPERUSER_ID, api


def _compute_browse_path(conn, drive_id, root_path, folder_name):
    """Return the relative browse path for a folder, or False."""
    path = False
    if (conn and conn.auth_method == 'badger' and conn.shared_link and
            drive_id and root_path and folder_name):
        path = u'{}/{}'.format(
            root_path.rstrip('/'), folder_name.lstrip('/')
        )
    return path


def _compute_file_browse_path(conn, drive_id, folder_path, file_name):
    """Return the relative browse path for a file, or False."""
    path = False
    if (conn and conn.auth_method == 'badger' and conn.shared_link and
            drive_id and folder_path and file_name):
        path = u'{}/{}'.format(
            folder_path.rstrip('/'), file_name.lstrip('/')
        )
    return path


def migrate(cr, version):
    """Backfill root_path on Badger connections and browse_path on items."""
    if not version:
        return
    env = api.Environment(cr, SUPERUSER_ID, {})

    connections = env['external.document.connection'].search([
        ('auth_method', '=', 'badger'),
        ('root_path', '=', False),
    ])
    if connections:
        connections._ensure_root_path()

    folders = env['external.document.folder'].search([
        ('browse_path', '=', False),
    ])
    for folder in folders:
        conn = folder.connection_id.sudo() if folder.connection_id else False
        drive_id = folder.external_drive_id or (
            conn.drive_id if conn else False
        )
        browse_path = _compute_browse_path(
            conn,
            drive_id,
            conn.root_path if conn else False,
            folder.origin_code,
        )
        if browse_path:
            folder.write({'browse_path': browse_path})

    files = env['external.document.file'].search([
        ('browse_path', '=', False),
    ])
    for file_rec in files:
        folder = file_rec.folder_id
        conn = folder.connection_id.sudo() if folder.connection_id else False
        drive_id = folder.external_drive_id or (
            conn.drive_id if conn else False
        )
        folder_path = folder.browse_path
        if not folder_path:
            folder_path = _compute_browse_path(
                conn,
                drive_id,
                conn.root_path if conn else False,
                folder.origin_code,
            )
        browse_path = _compute_file_browse_path(
            conn, drive_id, folder_path, file_rec.name,
        )
        if browse_path:
            file_rec.write({'browse_path': browse_path})

    # Backfill res_active and res_record_state on all existing folders.
    folder_env = env['external.document.folder']
    folders_needing_backfill = folder_env.search([])
    for folder in folders_needing_backfill:
        res_active = True
        if folder.res_model and folder.res_id:
            try:
                res_rec = env[folder.res_model].with_context(
                    active_test=False
                ).browse(folder.res_id)
                if res_rec.exists() and 'active' in res_rec._fields:
                    res_active = bool(res_rec.active)
            except Exception:
                res_active = True
        target_state = 'active' if res_active else 'archived'
        if (folder.res_active != res_active or
                folder.res_record_state != target_state):
            folder.write({
                'res_active': res_active,
                'res_record_state': target_state,
            })
