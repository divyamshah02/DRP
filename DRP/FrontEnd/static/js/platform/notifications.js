function NotificationsInit() {
    const icons = { info: 'info', success: 'check-circle', warning: 'alert-circle', danger: 'alert-circle' };
    const markAll = DRP.el('button', { type: 'button', class: 'btn btn-outline-secondary', onClick: async function () {
        await DRP.request('POST', DRP.ctx.urls.core_notifications + 'read-all/', {});
        DRP.bell.refresh();
        table.reload();
    } }, [DRP.icon('check'), ' Mark all as read']);
    const table = new DRP.DataTable({
        el: '#notifications-table', url: DRP.ctx.urls.core_notifications, searchPlaceholder: 'Notifications', toolbarActions: [markAll], noSearch: true,
        filters: [{ key: 'unread', label: 'All notifications', options: [{ value: 'true', label: 'Unread only' }] }],
        columns: [
            { key: 'title', label: 'Notification', render: function (n) {
                const text = DRP.el('div', { class: 'd-flex gap-3 align-items-start' }, [
                    DRP.el('span', { class: 'drp-note-icon is-' + n.level }, DRP.icon(icons[n.level] || 'info')),
                    DRP.el('div', {}, [DRP.el(n.link ? 'a' : 'span', { class: 'drp-cell-title' + (n.read ? ' fw-normal' : ''), href: n.link || null, text: n.title }),
                        n.body ? DRP.el('span', { class: 'drp-cell-sub', text: n.body }) : null])]);
                if (n.link) text.querySelector('a').addEventListener('click', function () { if (!n.read) DRP.request('POST', DRP.ctx.urls.core_notifications + n.id + '/read/', {}); });
                return text;
            } },
            { key: 'created_at', label: 'When', class: 'text-nowrap', render: function (n) { return DRP.fmt.datetime(n.created_at); } },
            { key: 'read', label: '', render: function (n) { return n.read ? '' : DRP.badge('New', 'primary'); } },
        ],
        empty: { title: 'Nothing here yet', text: 'Approvals, leave decisions and reminders about your work show up here.' },
    });
}
