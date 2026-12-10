odoo.define('calendar_attachment_fix.drop_overlay', function (require) {
    'use strict';

    var FormView = require('web.FormView');
    var endEvents = ['drop', 'dragend', 'blur', 'mousemove'];

    FormView.include({
        on_attach_callback: function () {
            this._super.apply(this, arguments);
            if (this.model === 'calendar.event' && this._remove_overlay &&
                    !this._calendarDropCleanup) {
                var cleanup = this._calendarDropCleanup =
                    this._clearCalendarDropOverlays.bind(this);
                // Capture drops even when the chatter handles them first.
                endEvents.forEach(function (eventName) {
                    window.addEventListener(eventName, cleanup, true);
                });
            }
        },

        on_detach_callback: function () {
            this._stopCalendarDropCleanup();
            return this._super.apply(this, arguments);
        },

        destroy: function () {
            this._stopCalendarDropCleanup();
            return this._super.apply(this, arguments);
        },

        _clearCalendarDropOverlays: function () {
            if (this._drop_overlay) {
                this._remove_overlay();
            }
            var chatter = this.fields.message_ids;
            if (chatter && chatter._drop_overlay) {
                chatter._remove_overlay();
            }
        },

        _stopCalendarDropCleanup: function () {
            var cleanup = this._calendarDropCleanup;
            if (cleanup) {
                this._clearCalendarDropOverlays();
                endEvents.forEach(function (eventName) {
                    window.removeEventListener(eventName, cleanup, true);
                });
                this._calendarDropCleanup = null;
            }
        },
    });
});
