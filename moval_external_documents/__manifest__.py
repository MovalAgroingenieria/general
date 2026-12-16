# -*- coding: utf-8 -*-
# Copyright 2026 Moval Agroingeniería
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl.html).

{
    'name': 'External Documents Management',
    'version': '10.0.1.1.1',
    'category': 'Document Management',
    'summary': (
        'Manage external documents (OneDrive, SharePoint, etc.) linked to '
        'partners without downloading files.'
    ),
    'description': """
External Documents Management
=============================
Provides a reusable framework to link external document folders and files
to Odoo records (partners, parcels, etc.) via a configurable connection.

Currently supports Microsoft Graph / OneDrive in read-only mode.

Features:
    - Configurable external document connections (OAuth2 tokens, etc.)
    - Link external folders to partners or any Odoo model/record
    - Cached document metadata (name, size, modification date, web URL)
    - Read-only access to external providers (no file download)
    - Security rules to protect sensitive document data
    - Tree visual explorer with multi-folder support, MIME icons,
      formatted size, and Sync button
    - Login-free file opening via controller endpoint

This module is designed to be provider-agnostic at the core level.
    """,
    'author': 'Moval Agroingeniería',
    'website': 'http://www.moval.es',
    'license': 'AGPL-3',
    'installable': True,
    'application': False,
    'depends': [
        'base',
        'mail',
    ],
    'data': [
        'security/moval_external_documents_groups.xml',
        'security/ir.model.access.csv',
        'security/external_document_security.xml',
        'data/external_document_cron.xml',
        'views/external_document_connection_views.xml',
        'views/external_document_folder_views.xml',
        'views/external_document_file_views.xml',
        'views/external_document_import_log_views.xml',
        'views/ext_documents_menus.xml',
        'views/ext_documents_views.xml',
        'views/res_partner_views.xml',
    ],
}
