/**
 * External Document Sync Widget
 *
 * Provides a reusable sync button that triggers the external folder
 * sync endpoint for the linked partner record and reloads the page
 * on success.
 */
odoo.define('moval_external_documents.ext_doc_sync_widget', function (require) {
    'use strict';

    var core = require('web.core');
    var widget = require('web.Widget');
    var Dialog = require('web.Dialog');

    var _t = core._t;

    var ExtDocSyncButton = widget.Class.extend({
        init: function (parent, options) {
            this._super(parent);
            this.syncUrl = options.syncUrl || '';
            this.syncingLabel = options.syncingLabel || _t('Syncing...');
            this.syncedLabel = options.syncedLabel || _t('Synced');
            this.isManager = options.isManager || false;
            this.onSyncSuccess = options.onSyncSuccess || null;
        },

        start: function () {
            return this._super.apply(this, arguments);
        },

        /**
         * Trigger the sync operation via JSON-RPC.
         * Disables the button during the request and reloads on success.
         */
        triggerSync: function (buttonEl) {
            if (!buttonEl) {
                return;
            }
            if (this.isManager !== true) {
                return;
            }
            if (buttonEl.disabled) {
                return;
            }

            var self = this;
            buttonEl.disabled = true;
            var origHtml = buttonEl.innerHTML;
            buttonEl.textContent = this.syncingLabel;

            $.ajax({
                url: this.syncUrl,
                type: 'POST',
                contentType: 'application/json',
                credentials: 'same-origin',
                data: JSON.stringify({
                    jsonrpc: '2.0',
                    method: 'call',
                    params: {},
                }),
            }).done(function (d) {
                var res = d && d.result ? d.result : d;
                if (res && res.success) {
                    buttonEl.textContent = self.syncedLabel;
                    setTimeout(function () {
                        if (self.onSyncSuccess) {
                            self.onSyncSuccess(res);
                        }
                        window.location.reload();
                    }, 800);
                } else {
                    buttonEl.disabled = false;
                    buttonEl.innerHTML = origHtml;
                    if (res && res.error) {
                        new Dialog(null, {
                            title: _t('Sync Failed'),
                            body: _.str.sprintf(
                                _t('Synchronization failed: %s'), res.error
                            ),
                        }).open();
                    }
                }
            }).fail(function () {
                buttonEl.disabled = false;
                buttonEl.innerHTML = origHtml;
                new Dialog(null, {
                    title: _t('Sync Failed'),
                    body: _t('An error occurred during synchronization.'),
                }).open();
            });
        },
    });

    return ExtDocSyncButton;
});

/**
 * Auto-sync watcher for the partner tree visual template.
 *
 * When the tree visual is rendered for a partner, this script checks
 * whether any linked folder needs a refresh (last_check_date is empty
 * or older than 60 seconds).  If so it fires a silent POST to the
 * partner-sync endpoint and reloads the tree on completion.
 */
odoo.define('moval_external_documents.auto_sync', function (require) {
    'use strict';

    var core = require('web.core');
    var widget = require('web.Widget');

    var _t = core._t;

    var AutoSyncWatcher = widget.Class.extend({
        init: function (parent, options) {
            this._super(parent);
            this.syncUrl = options.syncUrl || '';
            this.thresholdSeconds = options.thresholdSeconds || 60;
            this.isManager = options.isManager || false;
            this.lastCheckDate = options.lastCheckDate || false;
        },

        start: function () {
            var self = this;
            if (!this.syncUrl || !this.isManager) {
                return this._super.apply(this, arguments);
            }

            // If we have a last_check_date, check if it is older than threshold
            if (this.lastCheckDate) {
                var isoDate = this.lastCheckDate.replace(' ', 'T');
                if (isoDate.indexOf('Z') === -1 && isoDate.indexOf('+') === -1) {
                    isoDate += 'Z';
                }
                var lastMs = Date.parse(isoDate);
                if (!isNaN(lastMs)) {
                    var ageSec = (Date.now() - lastMs) / 1000;
                    if (ageSec < this.thresholdSeconds) {
                        return this._super.apply(this, arguments);
                    }
                }
            }

            // Auto-sync in background
            this._autoSync();
            return this._super.apply(this, arguments);
        },

        _autoSync: function () {
            var btn = document.querySelector('.sync-btn');
            if (btn) {
                btn.disabled = true;
                btn.innerHTML = '<i class="fa fa-refresh fa-spin"/> ' + _t('Syncing...');
            }

            $.ajax({
                url: this.syncUrl,
                type: 'POST',
                contentType: 'application/json',
                credentials: 'same-origin',
                data: JSON.stringify({
                    jsonrpc: '2.0',
                    method: 'call',
                    params: {},
                }),
            }).done(function (d) {
                var res = d && d.result ? d.result : d;
                if (res && res.success) {
                    setTimeout(function () {
                        window.location.reload();
                    }, 500);
                } else {
                    if (btn) {
                        btn.disabled = false;
                        btn.innerHTML = '<i class="fa fa-refresh"/> ' + _t('Sync Folders');
                    }
                }
            }).fail(function () {
                if (btn) {
                    btn.disabled = false;
                    btn.innerHTML = '<i class="fa fa-refresh"/> ' + _t('Sync Folders');
                }
            });
        },
    });

    return AutoSyncWatcher;
});

odoo.define('moval_external_documents.form_auto_reload', function (require) {
    'use strict';

    var FormView = require('web.FormView');

    FormView.include({
        start: function () {
            var self = this;
            var res = this._super.apply(this, arguments);
            if (this.model === 'res.partner' || this.model === 'external.document.folder') {
                this._extDocLastReload = 0;
                this._onExtDocSynced = function (ev) {
                    if (!ev || ev.origin !== window.location.origin) {
                        return;
                    }
                    if (!ev.data || ev.data.type !== 'moval_ext_doc_synced') {
                        return;
                    }
                    if (self.isDestroyed() || self.get('actual_mode') !== 'view') {
                        return;
                    }
                    var now = Date.now();
                    if (now - self._extDocLastReload < 3000) {
                        return;
                    }
                    self._extDocLastReload = now;
                    self.reload();
                };
                window.addEventListener('message', this._onExtDocSynced);
            }
            return res;
        },

        destroy: function () {
            if (this._onExtDocSynced) {
                window.removeEventListener('message', this._onExtDocSynced);
                this._onExtDocSynced = null;
            }
            return this._super.apply(this, arguments);
        },
    });
});
