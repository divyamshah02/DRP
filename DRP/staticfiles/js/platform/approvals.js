function openApprovalDetail(request, reload) {
    DRP.openForm({
        title: request.number + ' · ' + request.doc_type_label, size: 'lg', hideSubmit: true,
        fields: [{ type: 'content', render: function () {
            return DRP.el('div', {}, [
                DRP.el('dl', { class: 'drp-facts mb-3' }, [
                    ['Workflow', request.flow_name], ['Asked by', request.requested_by_name], ['Sent', DRP.fmt.datetime(request.created_at)],
                    ['Amount', request.amount !== null && request.amount !== undefined ? DRP.fmt.money(request.amount) : ''], ['Note', request.note],
                ].map(function (pair) { return DRP.el('div', {}, [DRP.el('dt', { text: pair[0] }), DRP.el('dd', { text: pair[1] || '—' })]); })),
                DRP.approvalSteps(request),
                DRP.el('a', { class: 'btn btn-outline-secondary btn-sm mt-3', href: request.url }, ['Open the document ', DRP.icon('arrow-right')]),
            ]);
        } }],
        onSubmit: function () { return Promise.resolve([true, { data: {} }]); },
    });
}

function ApprovalsInit() {
    let table = null;
    const reload = function () { DRP.bell.refresh(); table.reload(); };
    table = new DRP.DataTable({
        el: '#approvals-table', url: DRP.ctx.urls.core_approvals, searchPlaceholder: 'Approvals', noSearch: true,
        filters: [
            { key: 'scope', label: 'Waiting for me', options: [{ value: 'sent', label: 'Sent by me' }].concat(DRP.can('core.workflow.view') ? [{ value: 'all', label: 'Everyone' }] : []) },
            { key: 'status', label: 'Any status', options: [{ value: 'pending', label: 'Waiting' }, { value: 'approved', label: 'Approved' }, { value: 'rejected', label: 'Rejected' }, { value: 'cancelled', label: 'Cancelled' }] },
        ],
        columns: [
            { key: 'number', label: 'Document', render: function (r) {
                return DRP.el('div', {}, [DRP.el('a', { class: 'drp-cell-title', href: r.url, text: r.number }), DRP.el('span', { class: 'drp-cell-sub', text: r.title })]);
            } },
            { key: 'amount', label: 'Amount', class: 'drp-num', render: function (r) { return r.amount !== null && r.amount !== undefined ? DRP.fmt.money(r.amount) : '—'; } },
            { key: 'requested_by_name', label: 'Asked by' },
            { key: 'created_at', label: 'Sent', class: 'text-nowrap', render: function (r) { return DRP.fmt.dateOnly(r.created_at); } },
            { key: 'steps', label: 'Progress', render: function (r) {
                const current = r.steps.find(function (s) { return s.current; });
                const done = r.steps.filter(function (s) { return s.decision === 'approved'; }).length;
                return r.status === 'pending' && current ? 'Step ' + current.position + ' of ' + r.steps.length + ': ' + current.label : done + ' of ' + r.steps.length + ' steps approved';
            } },
            { key: 'status', label: 'Status', render: function (r) { return DRP.statusBadge(r.status === 'pending' ? 'submitted' : r.status, r.status_label); } },
        ],
        actions: function (row) {
            return [
                { label: 'Approve', icon: 'check', hidden: !row.can_decide, onClick: function () { DRP.decideApproval(row, true, reload); } },
                { label: 'Reject', icon: 'x', danger: true, hidden: !row.can_decide, onClick: function () { DRP.decideApproval(row, false, reload); } },
                { label: 'Cancel request', icon: 'ban', hidden: !row.can_cancel || row.can_decide, onClick: function () { DRP.cancelApproval(row, reload); } },
                { label: 'See the steps', icon: 'search', onClick: function () { openApprovalDetail(row, reload); } },
            ];
        },
        empty: { title: 'Nothing waiting for you', text: 'When something needs your sign-off it appears here and in your notifications.' },
    });
}
