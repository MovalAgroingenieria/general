# -*- coding: utf-8 -*-
# 2026 Moval Agroingeniería
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).

{
    'name': 'Calendar Attachment Fix',
    'summary': 'Normalize virtual calendar.event IDs in attachments',
    'version': '10.0.1.0.0',
    'category': 'Tools',
    'website': 'https://www.moval.es',
    'author': 'Moval Agroingeniería',
    'license': 'AGPL-3',
    'depends': [
        'calendar',
        'web',
    ],
    'data': [
        'views/resources.xml',
    ],
    'application': False,
    'installable': True,
}
