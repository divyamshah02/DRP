const ACTION_BADGE = { created: 'success', updated: 'primary', deleted: 'danger', signed_in: null, signed_out: null, sign_in_failed: 'warning' };

function fieldLabel(key) { return key.replace(/_id$/, '').replace(/_/g, ' ').replace(/^./, function (c) { return c.toUpperCase(); }); }

function openAuditDetail(entry) {
    const changes = Object.keys(entry.changes || {});
    DRP.openForm({
        title: entry.summary, size: 'lg', hideSubmit: true,
        fields: [
            { type: 'content', render: function () {
                return DRP.el('dl', { class: 'drp-facts mb-3' }, [
                    ['When', DRP.fmt.datetime(entry.created_at)], ['Who', entry.user_label || 'The system'], ['What', entry.action_label],
                    ['Record', entry.model_name ? entry.model_name + ' ' + entry.object_repr : ''], ['From address', entry.ip_address || ''],
                ].map(function (pair) { return DRP.el('div', {}, [DRP.el('dt', { text: pair[0] }), DRP.el('dd', { text: pair[1] || '—' })]); }));
            } },
            { type: 'content', render: function () {
                if (!changes.length) return DRP.el('p', { class: 'text-muted small mb-0', text: 'No field values were recorded for this entry.' });
                return DRP.el('div', { class: 'drp-table-wrap' }, DRP.el('table', { class: 'table align-middle mb-0' }, [
                    DRP.el('thead', {}, DRP.el('tr', {}, ['Field', 'Before', 'After'].map(function (h) { return DRP.el('th', { scope: 'col', text: h }); }))),
                    DRP.el('tbody', {}, changes.map(function (key) {
                        const pair = entry.changes[key];
                        const show = function (v) { return v === null || v === '' ? '—' : String(v); };
                        return DRP.el('tr', {}, [DRP.el('td', { class: 'fw-semibold', text: fieldLabel(key) }),
                            DRP.el('td', { class: 'text-muted', text: show(pair[0]) }), DRP.el('td', { text: show(pair[1]) })]);
                    })),
                ]));
            } },
        ],
        onSubmit: function () { return Promise.resolve([true, { data: {} }]); },
    });
}

async function AuditInit() {
    const [, facets] = await DRP.request('GET', DRP.ctx.urls.core_audit + 'facets/');
    const data = facets && facets.data ? facets.data : { models: [], users: [] };
    new DRP.DataTable({
        el: '#audit-table', url: DRP.ctx.urls.core_audit, searchPlaceholder: 'Search what happened or who did it', pageSize: 20,
        filters: [
            { key: 'action', label: 'Everything', options: [{ value: 'created', label: 'Created' }, { value: 'updated', label: 'Changed' }, { value: 'deleted', label: 'Deleted' },
                { value: 'signed_in', label: 'Signed in' }, { value: 'signed_out', label: 'Signed out' }, { value: 'sign_in_failed', label: 'Failed sign-ins' }] },
            { key: 'model', label: 'All records', options: data.models },
            { key: 'user', label: 'Anyone', options: data.users },
            { key: 'date_from', label: 'From', type: 'date' }, { key: 'date_to', label: 'To', type: 'date' },
        ],
        columns: [
            { key: 'created_at', label: 'When', class: 'text-nowrap', render: function (e) { return DRP.fmt.datetime(e.created_at); } },
            { key: 'user_label', label: 'Who', render: function (e) { return e.user_label || 'System'; } },
            { key: 'action', label: 'Action', render: function (e) { return DRP.badge(e.action_label, ACTION_BADGE[e.action]); } },
            { key: 'summary', label: 'What happened', render: function (e) { return e.summary; } },
            { key: 'ip_address', label: 'Address', class: 'text-nowrap font-monospace small', render: function (e) { return e.ip_address || '—'; } },
        ],
        actions: function (row) { return Object.keys(row.changes || {}).length || row.model_name ? [{ label: 'See details', icon: 'search', onClick: openAuditDetail }] : []; },
        empty: { title: 'Nothing recorded yet', text: 'Every change to your company records appears here.' },
    });
}
