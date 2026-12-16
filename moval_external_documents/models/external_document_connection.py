# -*- coding: utf-8 -*-
# Copyright 2026 Moval Agroingeniería
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl.html).

import base64
from datetime import datetime, timedelta
import json
import logging
import re

import requests
try:
    from urllib.parse import parse_qs, quote, unquote, urlsplit
except ImportError:
    from urllib import quote, unquote
    from urlparse import parse_qs, urlsplit

from odoo import api, fields, models, _
from odoo.exceptions import AccessError, ValidationError
from odoo.tools import ustr

_logger = logging.getLogger(__name__)


class ExternalDocumentConnection(models.Model):
    """Configuration for an external document provider connection."""

    _name = 'external.document.connection'
    _description = 'External Document Connection'
    _rec_name = 'name'
    _inherit = ['mail.thread']

    MANAGER_GROUP = 'moval_external_documents.group_ext_doc_manager'
    GRAPH_BASE = 'https://graph.microsoft.com/v1.0'
    BADGER_BASE = 'https://my.microsoftpersonalcontent.com/_api/v2.0'
    BADGER_TOKEN_URL = 'https://api-badgerp.svc.ms/v1.0/token'
    HTTP_TIMEOUT = (5, 30)
    MAX_PAGES = 100
    MAX_ITEMS = 10000
    MAX_RESPONSE_BYTES = 8 * 1024 * 1024
    METADATA_FIELDS = (
        'id,name,webUrl,size,file,folder,parentReference,lastModifiedDateTime'
    )

    name = fields.Char(
        string='Connection Name',
        required=True,
    )

    provider = fields.Selection(
        selection=[
            ('microsoft_graph', 'Microsoft Graph / OneDrive'),
            ('sharepoint', 'SharePoint'),
            ('google_drive', 'Google Drive'),
            ('nextcloud', 'Nextcloud'),
        ],
        string='Provider',
        required=True,
        default='microsoft_graph',
        help='The external document provider to connect to.',
    )

    auth_method = fields.Selection(
        selection=[
            ('oauth', 'OAuth 2.0 / Microsoft Graph'),
            ('badger', 'Badger / Shared Link (Experimental)'),
        ],
        string='Authentication Method',
        required=True,
        default='oauth',
    )

    shared_link = fields.Char(
        string='OneDrive Shared Link',
        groups=MANAGER_GROUP,
        copy=False,
        help='Existing authorized sharing link. Never creates public links.',
    )

    cid = fields.Char(
        string='OneDrive Personal Account ID',
        copy=False,
        help='User identifier for Badger-mode personal-drive URLs.',
    )

    badger_app_id = fields.Char(
        string='Badger Application ID',
        default='5cbed6ac-a083-4e14-b191-b4ba07653de2',
        groups=MANAGER_GROUP,
        help='Public application identifier used by the OneDrive web client.',
    )

    badger_token = fields.Text(
        string='Badger Token',
        groups=MANAGER_GROUP,
        copy=False,
    )

    badger_token_expires_at = fields.Datetime(
        string='Badger Token Expires At',
        groups=MANAGER_GROUP,
        copy=False,
    )

    client_id = fields.Char(
        string='Client ID',
        groups=MANAGER_GROUP,
        copy=False,
        help='The OAuth2 client ID for the provider.',
    )

    client_secret = fields.Char(
        string='Client Secret',
        groups=MANAGER_GROUP,
        copy=False,
        help='The OAuth2 client secret for the provider.',
    )

    tenant_id = fields.Char(
        string='Tenant ID',
        help='The tenant/organization ID for the provider.',
    )

    oauth_scope = fields.Char(
        string='Read-only OAuth Scopes',
        default='https://graph.microsoft.com/Files.Read.All offline_access',
        groups=MANAGER_GROUP,
        copy=False,
        help='Only explicitly supported read scopes are accepted.',
    )

    drive_id = fields.Char(
        string='Drive ID',
        help='The OneDrive/SharePoint drive ID to access.',
    )

    root_folder_id = fields.Char(
        string='Root Folder ID',
        help='The root folder ID in the external provider.',
    )

    root_path = fields.Char(
        string='Root Folder Path',
        copy=False,
        help='Path of the root folder inside the drive library, used to '
             'build direct browser links to sub-folders.',
    )

    access_token = fields.Text(
        string='Access Token',
        groups=MANAGER_GROUP,
        copy=False,
        help='OAuth2 access token. Stored in the database, not encrypted.',
    )

    refresh_token = fields.Text(
        string='Refresh Token',
        groups=MANAGER_GROUP,
        copy=False,
        help='The OAuth2 refresh token for token renewal.',
    )

    token_expires_at = fields.Datetime(
        string='Token Expires At',
        groups=MANAGER_GROUP,
        copy=False,
        help='The expiration datetime of the current access token.',
    )

    state = fields.Selection(
        selection=[
            ('draft', 'Draft'),
            ('confirmed', 'Confirmed'),
            ('error', 'Error'),
            ('disabled', 'Disabled'),
        ],
        string='Status',
        default='draft',
        copy=False,
        help='Whether this connection is active and ready to use.',
    )

    last_check_date = fields.Datetime(
        string='Last Check Date',
        help='Last date when the connection was validated.',
    )

    last_error = fields.Text(
        string='Last Error',
        help='Error message from the last connection check.',
    )

    discovery_state = fields.Selection(
        selection=[
            ('idle', 'Idle'),
            ('running', 'In Progress'),
            ('paused', 'Paused'),
            ('done', 'Done'),
            ('error', 'Error'),
        ],
        string='Discovery Status',
        default='idle',
        copy=False,
        help='Current status of the remote folder discovery inventory.',
    )

    discovery_next_link = fields.Char(
        string='Discovery Next Link',
        groups=MANAGER_GROUP,
        copy=False,
        help='Next page URL for resuming remote folder discovery.',
    )

    discovery_folder_count = fields.Integer(
        string='Discovered Folders Count',
        default=0,
        copy=False,
        help='Number of remote folders discovered so far.',
    )

    discovery_last_date = fields.Datetime(
        string='Last Discovery Date',
        copy=False,
        help='Date and time of the last folder discovery execution.',
    )

    discovery_remanent = fields.Text(
        string='Discovery Remanent State',
        groups=MANAGER_GROUP,
        copy=False,
        help='Serialized JSON data for remanent page items, subfolder queue, '
             'and seen item identifiers.',
    )

    company_id = fields.Many2one(
        'res.company',
        string='Company',
        default=lambda self: self.env.user.company_id,
        required=True,
    )

    note = fields.Text(
        string='Notes',
        help='Internal notes about this connection.',
    )

    @api.constrains('company_id')
    def _check_folder_companies(self):
        for record in self:
            folder_model = self.env['external.document.folder'].sudo()
            mismatch = folder_model.search_count(
                [
                    ('connection_id', '=', record.id),
                    ('company_id', '!=', record.company_id.id),
                ]
            )
            if mismatch:
                raise ValidationError(_(
                    'The connection and its folders must share a company.'
                ))

    @api.multi
    def name_get(self):
        """Return a human-readable name for the connection."""
        result = []
        for record in self:
            display_name = record.name
            if record.provider != 'microsoft_graph':
                provider_label = record.provider.replace('_', ' ').title()
                display_name = u'{} ({})'.format(display_name, provider_label)
            result.append((record.id, display_name))
        return result

    @api.multi
    def write(self, values):
        values = dict(values)
        if set(values).intersection((
                'auth_method', 'shared_link', 'badger_app_id', 'provider')):
            values.update({
                'badger_token': False,
                'badger_token_expires_at': False,
                'access_token': False,
                'refresh_token': False,
                'token_expires_at': False,
                'root_path': False,
                'state': 'draft',
                'last_error': False,
            })
        return super(ExternalDocumentConnection, self).write(values)

    @api.multi
    def action_confirm(self):
        """Isolate each connection and retain a safe error for the UI."""
        self._check_manager()
        for record in self:
            try:
                with self.env.cr.savepoint():
                    record._microsoft_graph_validate()
                    record.write({
                        'state': 'confirmed',
                        'last_error': False,
                        'last_check_date': fields.Datetime.now(),
                    })
            except Exception:
                self.env.clear()
                record.write({
                    'state': 'error',
                    'last_error': _(
                        'Validation failed. Check provider, read '
                        'permissions, drive configuration and connectivity.'
                    ),
                    'last_check_date': fields.Datetime.now(),
                })
        return True

    @api.multi
    def action_disable(self):
        """Disable the connection."""
        self._check_manager()
        self.write({'state': 'disabled'})
        return True

    @api.multi
    def action_reset_token(self):
        """Clear stored tokens and reset to draft."""
        self._check_manager()
        self.write({
            'access_token': False,
            'refresh_token': False,
            'token_expires_at': False,
            'badger_token': False,
            'badger_token_expires_at': False,
            'state': 'draft',
        })
        return True

    @api.model
    def _graph_segment(self, value):
        """Quote an opaque Graph identifier, never treat it as a path."""
        if not value:
            raise ValidationError(_('A drive or item identifier is required.'))
        raw = value if isinstance(value, bytes) else value.encode('utf-8')
        return quote(raw, safe='')

    @api.model
    def _validate_web_url(self, value):
        """Only HTTPS links without credentials are safe for act_url."""
        try:
            parsed = urlsplit(value or '')
            valid = (
                parsed.scheme == 'https' and
                parsed.hostname and
                not parsed.username and
                not parsed.password and
                not any(ord(char) < 33 for char in value) and
                '\\' not in value and
                parsed.port in (None, 443)
            )
        except (ValueError, TypeError):
            valid = False
        if not valid:
            raise ValidationError(
                _('The external link must be a valid HTTPS URL.')
            )
        return value

    @api.model
    def _graph_url(self, endpoint, expected_path=None):
        """Validate before attaching Authorization, including nextLink."""
        if self and self.auth_method == 'badger':
            url = self._badger_url(endpoint, expected_path=expected_path)
        else:
            if not isinstance(endpoint, (str, type(u''))):
                raise ValidationError(_('Invalid Graph metadata URL.'))
            if endpoint.startswith('/'):
                url = self.GRAPH_BASE + endpoint
            else:
                url = endpoint
            parsed = urlsplit(url)
            path = parsed.path
            allowed = re.match(
                r'^/v1\.0/(?:me/drives|users/[^/]+/drives|'
                r'drives/[^/]+(?:/root(?:/children)?|'
                r'/items/[^/]+(?:/children)?)?)$',
                path,
            )
            decoded = unquote(path)
            invalid_path = (
                parsed.scheme != 'https' or
                parsed.netloc != 'graph.microsoft.com' or
                parsed.fragment or
                not allowed or
                '\\' in decoded or
                any(part in ('.', '..') for part in decoded.split('/')) or
                any(ord(char) < 33 for char in url) or
                (expected_path and path != expected_path)
            )
            if invalid_path:
                raise ValidationError(_('Invalid Graph metadata URL.'))
            query = parse_qs(parsed.query, keep_blank_values=True)
            allowed_params = set(('$select', '$top', '$skip', '$skiptoken'))
            if set(query) - allowed_params:
                raise ValidationError(_('Unsupported Graph metadata query.'))
            if '$select' in query:
                fields_allowed = set(
                    self.METADATA_FIELDS.split(',') + ['driveType']
                )
                for selected in query['$select']:
                    if set(selected.split(',')) - fields_allowed:
                        raise ValidationError(
                            _('Unsupported Graph metadata fields.')
                        )
        return url

    @api.model
    def _badger_route_key(self, path):
        """Return a canonical route key for a Badger metadata path.

        Badger can return the same resource with a ``/personal/<cid>``
        prefix, percent-encoded ``!`` or OData ``items('ID')`` segments.
        Only the resource (drive, item and children tail) is compared,
        ignoring case; any other route returns False.
        """
        decoded = unquote(path or '')
        route_key = False
        share = re.match(
            r'^/(?:personal/[^/]+/)?_api/v2\.0/'
            r'shares/(?P<share>[^/]+)/driveItem(?P<tail>/children)?$',
            decoded,
        )
        if share:
            route_key = (
                'share', share.group('share'), share.group('tail') or '',
            )
        else:
            drive = re.match(
                r"^/(?:personal/[^/]+/)?_api/v2\.0/"
                r"drives(?:/|\(')(?P<drive>[^/'()]+)(?:'\))?"
                r"(?:(?P<root>/root)(?P<root_tail>/children)?|"
                r"/items(?:/|\(')(?P<item>[^/'()]+)(?:'\))?"
                r"(?P<item_tail>/children)?)?$",
                decoded,
            )
            if drive:
                item = (
                    '#root' if drive.group('root')
                    else drive.group('item') or ''
                )
                tail = (
                    drive.group('root_tail') or drive.group('item_tail') or ''
                )
                route_key = (
                    'drive', drive.group('drive').lower(), item.lower(), tail,
                )
        return route_key

    @api.model
    def _badger_url(self, endpoint, expected_path=None):
        """Validate Badger endpoint before attaching Authorization."""
        if not isinstance(endpoint, (str, type(u''))):
            raise ValidationError(_('Invalid Badger metadata URL.'))
        if endpoint.startswith('/personal/'):
            url = 'https://my.microsoftpersonalcontent.com' + endpoint
        elif endpoint.startswith('/'):
            url = self.BADGER_BASE + endpoint
        else:
            url = endpoint
        parsed = urlsplit(url)
        path = parsed.path
        route = self._badger_route_key(path)
        decoded = unquote(path)
        invalid_path = (
            parsed.scheme != 'https' or
            parsed.netloc != 'my.microsoftpersonalcontent.com' or
            parsed.fragment or
            not route or
            '\\' in decoded or
            any(part in ('.', '..') for part in decoded.split('/')) or
            any(ord(char) < 33 for char in url) or
            (expected_path and route != self._badger_route_key(expected_path))
        )
        if invalid_path:
            # Never log the query string: it may carry paging tokens.
            _logger.warning(
                'Badger URL rejected: host=%s path=%s expected=%s',
                parsed.netloc, path, expected_path,
            )
            raise ValidationError(_('Invalid Badger metadata URL.'))
        query = parse_qs(parsed.query, keep_blank_values=True)
        allowed_params = set(('$select', '$top', '$skip', '$skiptoken'))
        if set(query) - allowed_params:
            raise ValidationError(_('Unsupported Badger metadata query.'))
        return url

    @api.model
    def _validate_read_scopes(self, scope):
        """Use an allow-list for read-only OAuth scopes."""
        allowed = set((
            'openid', 'profile', 'email', 'offline_access', 'User.Read',
            'Files.Read', 'Files.Read.All', 'Sites.Read.All',
        ))
        scopes = (
            scope.split() if isinstance(scope, (str, type(u''))) else scope
        )
        if not scopes:
            raise ValidationError(
                _('Explicit read-only OAuth scopes are required.')
            )
        prefix = 'https://graph.microsoft.com/'
        for item in scopes:
            name = item[len(prefix):] if item.startswith(prefix) else item
            if name not in allowed:
                raise ValidationError(
                    _('Only read-only OAuth scopes are allowed.')
                )
        return True

    @api.model
    def _validate_token_scopes(self, token):
        """Check exposed JWT scopes, not its signature."""
        has_claims = False
        parts = token.split('.')
        if len(parts) == 3:
            try:
                payload = parts[1] + '=' * (-len(parts[1]) % 4)
                raw = base64.urlsafe_b64decode(payload).decode('utf-8')
                claims = json.loads(raw)
            except (ValueError, TypeError, UnicodeError):
                raise ValidationError(
                    _('The access token claims are invalid.')
                )
            exposed = claims.get('scp') or claims.get('roles')
            if exposed:
                self._validate_read_scopes(exposed)
                has_claims = True
        return has_claims

    @api.multi
    def _check_manager(self):
        if not self.env.user.has_group(self.MANAGER_GROUP):
            raise AccessError(_('Only external document managers may sync.'))
        self.check_access_rights('write')
        self.check_access_rule('write')
        return True

    @api.multi
    def _microsoft_graph_validate(self):
        """Validate the Microsoft Graph connection by fetching drive info."""
        self.ensure_one()
        self._check_manager()
        if self.provider != 'microsoft_graph':
            raise ValidationError(_('This provider is not implemented.'))
        if self.auth_method == 'badger':
            self._badger_resolve_root(self._badger_get_access_token())
        else:
            endpoint = '/drives/{}'.format(self._graph_segment(self.drive_id))
            result = self._microsoft_graph_request(
                endpoint, params={'$select': 'id,name,driveType'}
            )
            if result.get('id') != self.drive_id:
                raise ValidationError(
                    _('Graph did not return the configured drive.')
                )
        return True

    @api.multi
    def _microsoft_get_access_token(self):
        """Obtain or refresh a Microsoft Graph access token."""
        self.ensure_one()
        self._check_manager()
        if self.provider != 'microsoft_graph' or self.state == 'disabled':
            raise ValidationError(_('The Graph connection is unavailable.'))
        token = False
        if self.auth_method == 'badger':
            token = self._badger_get_access_token()
        else:
            if self.token_expires_at and self.access_token:
                expires_at = datetime.strptime(
                    self.token_expires_at, '%Y-%m-%d %H:%M:%S'
                )
                if expires_at > datetime.utcnow() + timedelta(seconds=60):
                    self._validate_token_scopes(self.access_token)
                    token = self.access_token
            if not token:
                token = self._microsoft_refresh_token()
        return token

    @api.multi
    def _microsoft_refresh_token(self):
        """Refresh the OAuth2 token using the stored refresh token."""
        self.ensure_one()
        self._check_manager()
        if (self.provider != 'microsoft_graph' or self.state == 'disabled' or
                self.auth_method != 'oauth'):
            raise ValidationError(_('The Graph connection is unavailable.'))
        tenant = self.tenant_id or ''
        if not re.match(r'^[A-Za-z0-9][A-Za-z0-9.-]{0,252}$', tenant):
            raise ValidationError(_('A valid Microsoft tenant is required.'))
        if not self.refresh_token or not self.client_id:
            raise ValidationError(_('OAuth refresh credentials are missing.'))
        self._validate_read_scopes(self.oauth_scope or '')
        data = {
            'client_id': self.client_id,
            'refresh_token': self.refresh_token,
            'grant_type': 'refresh_token',
            'scope': self.oauth_scope,
        }
        if self.client_secret:
            data['client_secret'] = self.client_secret
        token_url = (
            'https://login.microsoftonline.com/{}/oauth2/v2.0/token'.format(
                tenant
            )
        )
        try:
            response = requests.post(
                token_url,
                data=data,
                timeout=self.HTTP_TIMEOUT,
                allow_redirects=False,
            )
        except requests.RequestException:
            raise ValidationError(_('OAuth refresh transport failed.'))
        result = self._read_json_response(response)
        token = result.get('access_token')
        if (not isinstance(token, (str, type(u''))) or not token or
                result.get('token_type', '').lower() != 'bearer'):
            raise ValidationError(_('OAuth returned an invalid bearer token.'))
        if result.get('scope'):
            self._validate_read_scopes(result['scope'])
        elif not self._validate_token_scopes(token):
            raise ValidationError(_('OAuth did not expose read-only scopes.'))
        self._validate_token_scopes(token)
        try:
            expires_in = int(result.get('expires_in', 0))
        except (ValueError, TypeError):
            expires_in = 0
        if not 60 < expires_in <= 86400:
            raise ValidationError(
                _('OAuth returned an invalid token lifetime.')
            )
        values = {
            'access_token': token,
            'token_expires_at': fields.Datetime.to_string(
                datetime.utcnow() + timedelta(seconds=expires_in)
            ),
        }
        if result.get('refresh_token'):
            if not isinstance(result['refresh_token'], (str, type(u''))):
                raise ValidationError(
                    _('OAuth returned an invalid refresh token.')
                )
            values['refresh_token'] = result['refresh_token']
        self.write(values)
        return token

    @api.multi
    def _badger_get_access_token(self):
        """Obtain or refresh a Badger access token."""
        self.ensure_one()
        self._check_manager()
        token = False
        if self.badger_token_expires_at and self.badger_token:
            expires_at = datetime.strptime(
                self.badger_token_expires_at, '%Y-%m-%d %H:%M:%S'
            )
            if expires_at > datetime.utcnow() + timedelta(seconds=60):
                token = self.badger_token
        if not token:
            token = self._badger_refresh_token()
        return token

    @api.multi
    def _badger_redeem_share(self, token):
        """Redeem shared link using Badger token."""
        self.ensure_one()
        result = False
        if self.shared_link:
            b64 = base64.urlsafe_b64encode(
                self.shared_link.encode('utf-8')
            ).decode('utf-8').rstrip('=')
            encoded_share = 'u!' + b64
            redeem_url = '{}/shares/{}/driveItem'.format(
                self.BADGER_BASE, encoded_share
            )
            try:
                response = requests.get(
                    redeem_url,
                    headers={
                        'Authorization': 'Badger ' + token,
                        'Prefer': 'autoredeem',
                        'Accept': 'application/json',
                        'User-Agent': 'Mozilla/5.0',
                    },
                    timeout=self.HTTP_TIMEOUT,
                    allow_redirects=False,
                )
            except requests.RequestException:
                raise ValidationError(
                    _('Badger share redeem transport failed.')
                )
            result = self._read_json_response(response)
        return result

    @api.multi
    def _badger_refresh_token(self):
        """Request a new Badger token from Badger token service."""
        self.ensure_one()
        self._check_manager()
        app_id = self.badger_app_id or '5cbed6ac-a083-4e14-b191-b4ba07653de2'
        try:
            response = requests.post(
                self.BADGER_TOKEN_URL,
                json={'appId': app_id},
                headers={'User-Agent': 'Mozilla/5.0'},
                timeout=self.HTTP_TIMEOUT,
                allow_redirects=False,
            )
        except requests.RequestException:
            raise ValidationError(_('Badger token service transport failed.'))
        result = self._read_json_response(response)
        token = result.get('token')
        if not token or not isinstance(token, (str, type(u''))):
            raise ValidationError(
                _('Badger token service returned an invalid token.')
            )
        redeem_item = False
        if self.shared_link:
            redeem_item = self._badger_redeem_share(token)
        # Persist the OneDrive personal-account ID from the redeem response
        # so that subsequent syncs can build the correct /personal/{cid}/…
        # endpoint instead of the 404-prone /drives/… endpoint.
        cid = self.cid or ''
        if not cid and redeem_item:
            parent_path = (redeem_item.get('parentReference') or {}).get(
                'path'
            ) or ''
            if '/users/' in parent_path:
                cid = parent_path.split('/users/', 1)[1].split('/')[0]
        if not cid and redeem_item:
            drive_owner = (redeem_item.get('drive') or {}).get('owner') or {}
            user_info = drive_owner.get('user') or {}
            cid = user_info.get('id') or ''
        self.write({
            'badger_token': token,
            'badger_token_expires_at': fields.Datetime.to_string(
                datetime.utcnow() + timedelta(hours=1)
            ),
            'cid': cid or self.cid,
        })
        return token

    @api.multi
    def _badger_resolve_root(self, token):
        """Resolve and verify root folder and drive for Badger connection."""
        self.ensure_one()
        if not self.shared_link:
            raise ValidationError(
                _('A valid shared link is required for Badger authentication.')
            )
        item = self._badger_redeem_share(token)
        drive_id = item.get('parentReference', {}).get('driveId')
        root_id = item.get('id')
        if not drive_id or not root_id:
            raise ValidationError(
                _('Unable to resolve drive or root folder from shared link.')
            )
        # Extract the OneDrive personal-account ID for Badger URLs.
        parent_path = (item.get('parentReference') or {}).get('path') or ''
        cid = ''
        if '/users/' in parent_path:
            cid = parent_path.split('/users/', 1)[1].split('/')[0]
        # Fallback: try drive.owner.user.id when parentReference.path
        # does not contain /users/ (some shared-link responses omit it).
        if not cid:
            drive_owner = (item.get('drive') or {}).get('owner') or {}
            user_info = drive_owner.get('user') or {}
            cid = user_info.get('id') or ''
        vals = {
            'state': 'confirmed',
            'last_check_date': fields.Datetime.now(),
            'last_error': False,
        }
        if not self.drive_id:
            vals['drive_id'] = drive_id
        if not self.root_folder_id:
            vals['root_folder_id'] = root_id
        if cid and not self.cid:
            vals['cid'] = cid
        if root_id == (vals.get('root_folder_id') or self.root_folder_id):
            vals['root_path'] = self._root_path_from_item(item)
        self.write(vals)
        return True

    @api.model
    def _root_path_from_item(self, item):
        """Return the library-relative path of a Graph/Badger driveItem."""
        parent_path = (item.get('parentReference') or {}).get('path') or ''
        name = item.get('name') or ''
        marker = 'root:'
        parent_rel = ''
        if marker in parent_path:
            parent_rel = parent_path.split(marker, 1)[1].strip('/')
        parts = [part for part in (parent_rel, name) if part]
        return '/'.join(parts) or False

    @api.multi
    def _ensure_root_path(self):
        """Best effort: cache the root folder path (read-only metadata).

        For Badger/shared-link connections this also tries to extract the
        ``cid`` (personal-OneDrive user identifier) from the redeem response
        so that subsequent Graph calls use the ``/personal/<cid>/`` prefix.
        """
        for record in self:
            if record.auth_method != 'badger' or not record.drive_id:
                continue
            if record.root_folder_id and not record.root_path:
                try:
                    if record.cid:
                        endpoint = (
                            '/personal/{}/_api/v2.0/drives/{}/items/{}'.format(
                                record._graph_segment(record.cid),
                                record._graph_segment(record.drive_id),
                                record._graph_segment(record.root_folder_id),
                            )
                        )
                    else:
                        endpoint = '/drives/{}/items/{}'.format(
                            record._graph_segment(record.drive_id),
                            record._graph_segment(record.root_folder_id),
                        )
                    item = record._microsoft_graph_request(endpoint)
                    root_path = record._root_path_from_item(item)
                    if not root_path and record.shared_link:
                        token = record._badger_get_access_token()
                        item = record._badger_redeem_share(token)
                        root_path = record._root_path_from_item(item)
                    if root_path:
                        vals = {'root_path': root_path}
                        parent_path = (
                            (item.get('parentReference') or {}).get('path') or
                            ''
                        )
                        if '/users/' in parent_path and not record.cid:
                            cid = parent_path.split('/users/', 1)[1].split(
                                '/'
                            )[0]
                            if cid:
                                vals['cid'] = cid
                        record.write(vals)
                except Exception as exc:
                    _logger.warning(
                        'Cannot resolve root path of connection %s: %s',
                        record.id, ustr(exc),
                    )

            # Extra pass: when cid is still empty but we have a shared link,
            # try to extract it from the redeem response (parentReference.path
            # or drive.owner.user.id).
            if (not record.cid and record.shared_link and
                    record.auth_method == 'badger'):
                try:
                    token = record._badger_get_access_token()
                    redeem_item = record._badger_redeem_share(token)
                    if redeem_item:
                        parent_path = (
                            (redeem_item.get('parentReference') or {}).get(
                                'path'
                            ) or ''
                        )
                        if '/users/' in parent_path:
                            extracted_cid = parent_path.split(
                                '/users/', 1
                            )[1].split('/')[0]
                            if extracted_cid:
                                record.write({'cid': extracted_cid})
                                continue
                        drive_owner = (
                            (redeem_item.get('drive') or {}).get(
                                'owner'
                            ) or {}
                        )
                        user_id = (
                            (drive_owner.get('user') or {}).get('id') or ''
                        )
                        if user_id and not record.cid:
                            record.write({'cid': user_id})
                except Exception:
                    pass
        return True

    @api.model
    def _read_json_response(self, response):
        try:
            if response.status_code == 429:
                raise ValidationError(
                    _('Rate limit exceeded (HTTP 429) from external provider.')
                )
            if not 200 <= response.status_code < 300:
                raise ValidationError(
                    _('The remote service rejected the metadata request.')
                )
            if len(response.content) > self.MAX_RESPONSE_BYTES:
                raise ValidationError(_('The metadata response is too large.'))
            try:
                result = response.json()
            except (ValueError, TypeError):
                raise ValidationError(
                    _('The remote service returned invalid JSON.')
                )
            if not isinstance(result, dict) or result.get('error'):
                raise ValidationError(
                    _('The remote metadata response is invalid.')
                )
        finally:
            response.close()
        return result

    @api.multi
    def _microsoft_graph_request(self, endpoint, params=None):
        """Make a GET request to the Microsoft Graph API."""
        self.ensure_one()
        self._check_manager()
        url = self._graph_url(endpoint)
        if params:
            url = requests.Request('GET', url, params=params).prepare().url
            self._graph_url(url)
        token = self._microsoft_get_access_token()
        scheme = 'Badger ' if self.auth_method == 'badger' else 'Bearer '
        headers = {
            'Authorization': scheme + token,
            'Accept': 'application/json',
        }
        if self.auth_method == 'badger':
            headers['Prefer'] = 'autoredeem'
            headers['User-Agent'] = 'Mozilla/5.0'
        try:
            response = requests.get(
                url,
                headers=headers,
                timeout=self.HTTP_TIMEOUT,
                allow_redirects=False,
            )
        except requests.RequestException:
            raise ValidationError(_('Graph metadata transport failed.'))
        if (response.status_code in (401, 403, 404) and
                self.auth_method == 'badger'):
            old_status = response.status_code
            response.close()
            if old_status == 404 and self.shared_link:
                self._badger_redeem_share(token)
            else:
                token = self._badger_refresh_token()
                headers['Authorization'] = 'Badger ' + token
            try:
                response = requests.get(
                    url,
                    headers=headers,
                    timeout=self.HTTP_TIMEOUT,
                    allow_redirects=False,
                )
            except requests.RequestException:
                raise ValidationError(_('Graph metadata transport failed.'))
        return self._read_json_response(response)

    @api.multi
    def _microsoft_graph_collection(self, endpoint, params=None):
        """Return a complete bounded collection or raise ValidationError."""
        self.ensure_one()
        url = self._graph_url(endpoint)
        path = urlsplit(url).path
        seen_urls = set()
        seen_items = set()
        result = []
        completed = False
        for page in range(self.MAX_PAGES):
            if url in seen_urls:
                raise ValidationError(_('Graph pagination repeated a page.'))
            seen_urls.add(url)
            payload = self._microsoft_graph_request(
                url, params=params if page == 0 else None
            )
            items = payload.get('value')
            if not isinstance(items, list):
                raise ValidationError(
                    _('Graph returned an incomplete collection.')
                )
            for item in items:
                item_id = item.get('id') if isinstance(item, dict) else None
                if (not isinstance(item_id, (str, type(u''))) or
                        not item_id or item_id in seen_items):
                    raise ValidationError(
                        _('Graph returned invalid or duplicate items.')
                    )
                seen_items.add(item_id)
                result.append(item)
                if len(result) > self.MAX_ITEMS:
                    raise ValidationError(
                        _('The Graph item limit was reached.')
                    )
            if '@odata.nextLink' not in payload:
                completed = True
                break
            url = self._graph_url(
                payload['@odata.nextLink'], expected_path=path
            )
        if not completed:
            raise ValidationError(_('The Graph page limit was reached.'))
        return result

    @api.multi
    def _microsoft_graph_list_drives(self, user_ids=None):
        """List available drives for the connection."""
        self.ensure_one()
        self._check_manager()
        result = []
        if user_ids:
            for user_id in user_ids:
                endpoint = '/users/{}/drives'.format(
                    self._graph_segment(user_id)
                )
                result.extend(self._microsoft_graph_collection(
                    endpoint, params={'$select': 'id,name,driveType'}
                ))
                if len(result) > self.MAX_ITEMS:
                    raise ValidationError(
                        _('The Graph item limit was reached.')
                    )
        else:
            result = self._microsoft_graph_collection(
                '/me/drives', params={'$select': 'id,name,driveType'}
            )
        return result

    @api.multi
    def action_reset_discovery(self):
        """Reset discovery state and pagination cursor."""
        self.ensure_one()
        self._check_manager()
        self.write({
            'discovery_state': 'idle',
            'discovery_next_link': False,
            'discovery_folder_count': 0,
            'discovery_remanent': False,
        })
        return True

    @api.multi
    def discover_remote_folders(self, batch_size=500, max_pages=10,
                                resume=False):
        """Discover remote folders in bounded batches with resumption."""
        self.ensure_one()
        self._check_manager()
        if (self.company_id and
                self.company_id not in self.env.user.company_ids):
            raise AccessError(
                _('You are not allowed to access this connection company.')
            )

        token = self._microsoft_get_access_token()
        if not token:
            raise ValidationError(_('No valid access token available.'))

        drive_id = self.drive_id
        root_id = self.root_folder_id
        if self.auth_method == 'badger' and (not drive_id or not root_id):
            self._badger_resolve_root(token)
            drive_id = self.drive_id
            root_id = self.root_folder_id
        if self.auth_method == 'badger' and not self.root_path:
            self._ensure_root_path()

        if root_id and drive_id:
            # Badger mode requires the personal-drive path prefix.
            cid_val = self.cid or drive_id
            if self.auth_method == 'badger' and cid_val:
                endpoint = (
                    '/personal/{}/_api/v2.0/drives/{}/items/{}/children'
                    .format(
                        self._graph_segment(cid_val),
                        self._graph_segment(drive_id),
                        self._graph_segment(root_id),
                    )
                )
            else:
                endpoint = '/drives/{}/items/{}/children'.format(
                    self._graph_segment(drive_id),
                    self._graph_segment(root_id),
                )
        elif drive_id:
            endpoint = '/drives/{}/root/children'.format(
                self._graph_segment(drive_id)
            )
        else:
            endpoint = '/me/drive/root/children'

        batch_size = max(1, int(batch_size or 500))
        max_pages = max(1, int(max_pages or 10))
        result = False

        if resume and (
            self.discovery_state == 'done' or (
                not self.discovery_next_link and not self.discovery_remanent
            )
        ):
            result = {
                'folders': [],
                'completed': True,
                'next_link': False,
                'count': 0,
                'total_count': self.discovery_folder_count,
                'state': 'done',
            }
        else:
            if not resume:
                self.write({
                    'discovery_folder_count': 0,
                    'discovery_next_link': False,
                    'discovery_remanent': False,
                    'discovery_state': 'running',
                })

            remanent_items = []
            subfolder_queue = []
            seen_items = set()

            if resume and self.discovery_remanent:
                try:
                    state_data = json.loads(self.discovery_remanent)
                    remanent_items = state_data.get('remanent_items') or []
                    subfolder_queue = (
                        state_data.get('subfolder_queue') or []
                    )
                    seen_items = set(state_data.get('seen_items') or [])
                except Exception:
                    remanent_items = []
                    subfolder_queue = []
                    seen_items = set()

            if resume and self.discovery_next_link:
                start_url = self._graph_url(self.discovery_next_link)
            elif not resume:
                start_url = self._graph_url(endpoint)
            else:
                start_url = False

            if not start_url and subfolder_queue:
                start_url = self._graph_url(subfolder_queue.pop(0))

            path = urlsplit(start_url).path if start_url else ''
            url = start_url
            seen_urls = set()
            folders = []
            completed = False
            current_page = 0

            # 1. Process pending remanent items from earlier batch
            if remanent_items:
                processed_remanents = 0
                for item in list(remanent_items):
                    if not isinstance(item, dict):
                        processed_remanents += 1
                        continue
                    item_id = item.get('id')
                    if (not isinstance(item_id, (str, type(u''))) or
                            not item_id or item_id in seen_items):
                        processed_remanents += 1
                        continue
                    seen_items.add(item_id)

                    if item.get('folder') is not None:
                        web_url = item.get('webUrl') or False
                        if web_url:
                            web_url = self._validate_web_url(web_url)
                        parent_ref = item.get('parentReference') or {}
                        folder_dict = {
                            'external_item_id': item_id,
                            'name': item.get('name') or item_id,
                            'origin_code': item.get('name') or item_id,
                            'web_url': web_url,
                            'external_drive_id': (
                                parent_ref.get('driveId') or
                                drive_id or False
                            ),
                            'parent_folder_id': parent_ref.get('id') or False,
                            'child_count': (item.get('folder') or {}).get(
                                'childCount', 0
                            ),
                            'size': int(item.get('size') or 0),
                        }
                        if (self.auth_method == 'badger' and
                                self.shared_link and drive_id):
                            root_path = self.root_path or ''
                            if root_path:
                                folder_path = u'{}/{}'.format(
                                    root_path.rstrip('/'),
                                    folder_dict['origin_code'].lstrip('/'),
                                )
                                folder_dict['browse_path'] = folder_path
                        folders.append(folder_dict)

                    processed_remanents += 1
                    if len(folders) >= batch_size:
                        break
                remanent_items = remanent_items[processed_remanents:]

            # 2. Paginate remote collection if batch size not yet reached
            params = {
                '$select': (
                    'id,name,webUrl,parentReference,size,folder,'
                    'lastModifiedDateTime'
                ),
                '$top': str(min(batch_size, 200)),
            }

            while ((url or subfolder_queue) and
                    current_page < max_pages and
                    len(folders) < batch_size):
                if not url and subfolder_queue:
                    url = self._graph_url(subfolder_queue.pop(0))
                    path = urlsplit(url).path

                if not url:
                    break

                if url in seen_urls:
                    raise ValidationError(
                        _('Graph pagination repeated a page.')
                    )
                seen_urls.add(url)
                current_page += 1

                payload = self._microsoft_graph_request(
                    url,
                    params=params if not urlsplit(url).query else None,
                )
                items = payload.get('value')
                if not isinstance(items, list):
                    raise ValidationError(
                        _('Graph returned an incomplete collection.')
                    )

                next_link = payload.get('@odata.nextLink')
                next_url = (
                    self._graph_url(next_link, expected_path=path)
                    if next_link else False
                )

                consumed_items = 0
                for idx, item in enumerate(items):
                    consumed_items = idx + 1
                    if not isinstance(item, dict):
                        continue
                    item_id = item.get('id')
                    if (not isinstance(item_id, (str, type(u''))) or
                            not item_id or item_id in seen_items):
                        continue
                    seen_items.add(item_id)

                    if item.get('folder') is not None:
                        web_url = item.get('webUrl') or False
                        if web_url:
                            web_url = self._validate_web_url(web_url)
                        parent_ref = item.get('parentReference') or {}
                        folder_dict = {
                            'external_item_id': item_id,
                            'name': item.get('name') or item_id,
                            'origin_code': item.get('name') or item_id,
                            'web_url': web_url,
                            'external_drive_id': (
                                parent_ref.get('driveId') or
                                drive_id or False
                            ),
                            'parent_folder_id': parent_ref.get('id') or False,
                            'child_count': (item.get('folder') or {}).get(
                                'childCount', 0
                            ),
                            'size': int(item.get('size') or 0),
                        }
                        if (self.auth_method == 'badger' and
                                self.shared_link and drive_id):
                            root_path = self.root_path or ''
                            if root_path:
                                folder_path = u'{}/{}'.format(
                                    root_path.rstrip('/'),
                                    folder_dict['origin_code'].lstrip('/'),
                                )
                                folder_dict['browse_path'] = folder_path
                        folders.append(folder_dict)

                    if len(folders) >= batch_size:
                        if consumed_items < len(items):
                            remanent_items = items[consumed_items:]
                        else:
                            remanent_items = []
                        url = next_url
                        break
                else:
                    remanent_items = []
                    url = next_url

                if len(folders) >= batch_size:
                    break

            if not url and not remanent_items and not subfolder_queue:
                completed = True

            new_count = self.discovery_folder_count + len(folders)
            state = 'done' if completed else 'paused'
            remanent_data = False
            if not completed:
                remanent_data = json.dumps({
                    'remanent_items': remanent_items,
                    'subfolder_queue': subfolder_queue,
                    'seen_items': list(seen_items),
                })

            vals = {
                'discovery_state': state,
                'discovery_next_link': url if not completed else False,
                'discovery_folder_count': new_count,
                'discovery_last_date': fields.Datetime.now(),
                'discovery_remanent': remanent_data,
            }
            self.write(vals)

            result = {
                'folders': folders,
                'completed': completed,
                'next_link': url if not completed else False,
                'count': len(folders),
                'total_count': new_count,
                'state': state,
            }
        return result

    @api.multi
    def _append_redeem_to_url(self, url):
        """Append Badger redeem query parameter to onedrive.live.com URLs."""
        self.ensure_one()
        result_url = url
        if (result_url and self.auth_method == 'badger' and
                self.shared_link and 'onedrive.live.com' in result_url and
                'redeem=' not in result_url and
                'authkey=' not in result_url):
            redeem = base64.urlsafe_b64encode(
                self.shared_link.encode('utf-8')
            ).decode('utf-8').rstrip('=')
            separator = '&' if '?' in result_url else '?'
            result_url = '{}{}redeem={}'.format(
                result_url, separator, redeem
            )
        return result_url

    @api.multi
    def _append_authkey_to_url(self, url):
        """Return the URL with the Badger redeem parameter only.

        Tokens are never written into URLs (they would leak through the
        browser history and server logs).
        """
        self.ensure_one()
        return self._append_redeem_to_url(url)

    @api.multi
    def _onedrive_browse_url(
            self, relative_path=None, item_id=None, is_folder=True):
        """Build a share-authorised browser link to an item of the share.

        In Badger mode (OneDrive Personal migrated to SharePoint), the URL
        must use ``id=<external_item_id>&cid=<cid_or_drive_id>&ithint=folder
        &migratedtospo=true&redeem=<redeem>``.  Never use ``e=`` (legacy
        authkey), ``fromShare``, or ``sharingv2`` which cause login loops.
        """
        self.ensure_one()
        url = False
        cid_val = self.cid or self.drive_id or ''
        if self.auth_method == 'badger' and self.shared_link and cid_val:
            redeem = base64.urlsafe_b64encode(
                self.shared_link.encode('utf-8')
            ).decode('utf-8').rstrip('=')
            if item_id:
                params = [
                    ('id', item_id),
                    ('cid', cid_val),
                ]
                if is_folder:
                    params.append(('ithint', 'folder'))
                query = '&'.join(
                    '{}={}'.format(
                        key, quote(ustr(value).encode('utf-8'), safe='')
                    )
                    for key, value in params
                )
                url = (
                    'https://onedrive.live.com/?{}&redeem={}'
                    '&v=validatepermission'
                ).format(query, redeem)
            elif relative_path and self.drive_id:
                library = '/personal/{}/Documents'.format(
                    self.drive_id.lower()
                )
                params = [
                    ('id', u'{}/{}'.format(
                        library, relative_path.strip('/'))),
                    ('cid', cid_val),
                ]
                if is_folder:
                    params.append(('ithint', 'folder'))
                query = '&'.join(
                    '{}={}'.format(
                        key, quote(ustr(value).encode('utf-8'), safe='')
                    )
                    for key, value in params
                )
                url = (
                    'https://onedrive.live.com/?{}&redeem={}'
                    '&v=validatepermission'
                ).format(query, redeem)
        return url

    @api.multi
    def _get_file_download_url(self, drive_id, item_id):
        """Return a pre-signed download URL for a file via Graph API."""
        self.ensure_one()
        download_url = False
        if drive_id and item_id:
            try:
                if self.auth_method == 'badger':
                    cid_val = self.cid or drive_id
                    endpoint = (
                        '/personal/{}/_api/v2.0/drives/{}/items/{}'
                    ).format(
                        self._graph_segment(cid_val),
                        self._graph_segment(drive_id),
                        self._graph_segment(item_id),
                    )
                else:
                    endpoint = '/drives/{}/items/{}'.format(
                        self._graph_segment(drive_id),
                        self._graph_segment(item_id),
                    )
                result = self._microsoft_graph_request(endpoint)
                download_url = (
                    result.get('@microsoft.graph.downloadUrl') or
                    result.get('@content.downloadUrl') or
                    False
                )
            except Exception as exc:
                _logger.warning(
                    'Could not resolve downloadUrl for item %s: %s',
                    item_id, ustr(exc),
                )
                download_url = False
        return download_url
