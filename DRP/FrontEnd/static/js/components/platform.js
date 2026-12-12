// Platform-wide pieces used on many pages: the notification bell, the approval panel and
// attachments on a document page, and the file dialogs shared with the document library.

// ---- Notification bell ----------------------------------------------------------
DRP.bell = (function () {
    let box = null;
    let timer = null;
    const levelIcon = { info: 'info', success: 'check-circle', warning: 'alert-circle', danger: 'alert-circle' };

    function ago(iso) {
        const seconds = Math.max(1, Math.round((Date.now() - new Date(iso).getTime()) / 1000));
        if (seconds < 60) return 'just now';
        if (seconds < 3600) return Math.round(seconds / 60) + ' min ago';
        if (seconds < 86400) return Math.round(seconds / 3600) + ' h ago';
        return Math.round(seconds / 86400) + ' d ago';
    }

    function render(summary) {
        const badge = box.querySelector('[data-bell-count]');
        badge.textContent = summary.unread > 99 ? '99+' : String(summary.unread);
        badge.classList.toggle('d-none', summary.unread === 0);
        box.querySelector('button.btn-icon').setAttribute('aria-label', 'Notifications' + (summary.unread ? ', ' + summary.unread + ' unread' : ''));
        const list = box.querySelector('[data-bell-list]');
        if (!summary.latest.length) {
            list.replaceChildren(DRP.el('p', { class: 'text-muted small text-center my-4', text: 'You are all caught up.' }));
            return;
        }
        list.replaceChildren(...summary.latest.map(function (n) {
            const row = DRP.el(n.link ? 'a' : 'div', { class: 'drp-note is-' + n.level + (n.read ? '' : ' is-unread'), href: n.link || null }, [
                DRP.icon(levelIcon[n.level] || 'info'),
                DRP.el('span', { class: 'drp-note-text' }, [DRP.el('span', { class: 'drp-note-title', text: n.title }),
                    n.body ? DRP.el('span', { class: 'drp-note-body', text: n.body }) : null, DRP.el('span', { class: 'drp-note-time', text: ago(n.created_at) })]),
            ]);
            row.addEventListener('click', function () { if (!n.read) DRP.request('POST', DRP.ctx.urls.core_notifications + n.id + '/read/', {}); });
            return row;
        }));
    }

    async function refresh() {
        const [ok, result] = await DRP.request('GET', DRP.ctx.urls.core_notifications + 'summary/');
        if (ok) render(result.data);
    }

    return {
        init: function () {
            box = document.getElementById('bell');
            if (!box) return;
            refresh();
            timer = setInterval(function () { if (!document.hidden) refresh(); }, 60000);
            box.querySelector('[data-bell-all]').addEventListener('click', async function () {
                await DRP.request('POST', DRP.ctx.urls.core_notifications + 'read-all/', {});
                refresh();
            });
            box.addEventListener('show.bs.dropdown', refresh);
        },
        refresh: refresh,
    };
})();

// ---- Approval panel on a document page --------------------------------------------
// Where the document stands with its approval workflow, with the buttons that move it on.
DRP.approvalPanel = function (state, ctx) {
    if (!state || !state.applies) return null;
    const request = state.request;
    const body = [];

    if (!request || ['rejected', 'cancelled'].includes(request.status)) {
        if (request) body.push(DRP.el('p', { class: 'text-muted small mb-2', text: 'The last request was ' + request.status_label.toLowerCase() + '.' }));
        body.push(DRP.el('p', { class: 'mb-3', text: 'The "' + state.flow + '" workflow applies, so this needs sign-off before it can go ahead.' }));
        if (state.can_submit) {
            body.push(DRP.el('button', { type: 'button', class: 'btn btn-primary', onClick: function () { sendForApproval(ctx); } }, [DRP.icon('check-circle'), ' Send for approval']));
        }
    } else {
        body.push(DRP.el('p', { class: 'mb-3' }, [DRP.statusBadge(request.status === 'pending' ? 'submitted' : request.status, request.status_label), ' ',
            DRP.el('span', { class: 'text-muted small', text: request.flow_name + ' · asked by ' + request.requested_by_name + ' on ' + DRP.fmt.dateOnly(request.created_at) })]));
        body.push(DRP.approvalSteps(request));
        const buttons = [];
        if (request.can_decide) {
            buttons.push(DRP.el('button', { type: 'button', class: 'btn btn-primary', onClick: function () { DRP.decideApproval(request, true, ctx.reload); } }, [DRP.icon('check'), ' Approve']));
            buttons.push(DRP.el('button', { type: 'button', class: 'btn btn-outline-danger', onClick: function () { DRP.decideApproval(request, false, ctx.reload); } }, [DRP.icon('x'), ' Reject']));
        }
        if (request.can_cancel) {
            buttons.push(DRP.el('button', { type: 'button', class: 'btn btn-outline-secondary', onClick: function () { DRP.cancelApproval(request, ctx.reload); } }, 'Cancel request'));
        }
        if (buttons.length) body.push(DRP.el('div', { class: 'd-flex gap-2 flex-wrap mt-3' }, buttons));
    }
    return DRP.el('div', { class: 'card mb-4' }, [
        DRP.el('div', { class: 'card-header' }, 'Approval'), DRP.el('div', { class: 'card-body' }, body)]);
};

DRP.approvalSteps = function (request) {
    return DRP.el('ol', { class: 'drp-steps' }, request.steps.map(function (step) {
        const done = step.decision !== 'waiting';
        return DRP.el('li', { class: 'drp-step' + (done ? ' is-' + step.decision : '') + (step.current ? ' is-current' : '') }, [
            DRP.el('span', { class: 'drp-step-mark' }, done ? DRP.icon(step.decision === 'approved' ? 'check' : 'x') : String(step.position)),
            DRP.el('span', { class: 'drp-step-text' }, [
                DRP.el('span', { class: 'drp-cell-title', text: step.label }),
                DRP.el('span', { class: 'drp-cell-sub', text: done ? (step.decision === 'approved' ? 'Approved' : 'Rejected') + ' by ' + step.decided_by_name + ' · ' + DRP.fmt.datetime(step.decided_at)
                    : (step.current ? 'Waiting for this step' : 'Not reached yet') }),
                step.comment ? DRP.el('span', { class: 'drp-cell-sub fst-italic', text: '"' + step.comment + '"' }) : null,
            ]),
        ]);
    }));
};

function sendForApproval(ctx) {
    DRP.openForm({
        title: 'Send ' + ctx.number + ' for approval', submitText: 'Send for approval', size: 'md',
        fields: [{ name: 'note', label: 'Note for the approvers', type: 'textarea', col: 12, maxlength: 300, help: 'Optional.' }],
        onSubmit: function (body) { return DRP.request('POST', DRP.ctx.urls.core_approvals + 'submit/', { doc_type: ctx.type, object_id: ctx.id, note: body.note || '' }); },
        onSuccess: function () { DRP.toast('Sent for approval.'); ctx.reload(); },
    });
}

DRP.decideApproval = function (request, approve, done) {
    DRP.openForm({
        title: (approve ? 'Approve ' : 'Reject ') + request.number, submitText: approve ? 'Approve' : 'Reject', size: 'md',
        fields: [{ name: 'comment', label: approve ? 'Comment' : 'Reason', type: 'textarea', col: 12, maxlength: 300, required: !approve,
                   help: approve ? 'Optional.' : 'The person who asked sees this.' }],
        onSubmit: function (body) { return DRP.request('POST', DRP.ctx.urls.core_approvals + request.id + '/decide/', { approve: approve, comment: body.comment || '' }); },
        onSuccess: function () { DRP.toast(approve ? 'Approved.' : 'Rejected.'); DRP.bell.refresh(); done(); },
    });
};

DRP.cancelApproval = async function (request, done) {
    const confirmed = await DRP.confirm({ title: 'Cancel this request?', message: request.number + ' goes back to its owner and can be sent again.', confirmText: 'Cancel request', danger: true });
    if (!confirmed) return;
    const [ok, result] = await DRP.request('POST', DRP.ctx.urls.core_approvals + request.id + '/cancel/', {});
    if (ok) { DRP.toast('Request cancelled.'); done(); } else { DRP.toast(DRP.errorText(result), 'danger'); }
};

// ---- Files ---------------------------------------------------------------------------
DRP.fileSize = function (bytes) {
    if (bytes < 1024) return bytes + ' B';
    if (bytes < 1048576) return Math.round(bytes / 1024) + ' KB';
    return (bytes / 1048576).toFixed(1) + ' MB';
};

// Upload a new file (optionally attached to a record). `done` runs after it is saved.
DRP.openUploadForm = async function (options, done) {
    const link = options.link || null;
    const [, categories] = await DRP.request('GET', DRP.ctx.urls.core_files + 'categories/');
    DRP.openForm({
        title: link ? 'Attach a file to ' + link.label : 'Add a document', submitText: 'Upload', size: 'md',
        fields: [
            { name: 'file', label: 'File', type: 'file', required: true, accept: '.pdf,.png,.jpg,.jpeg,.webp,.gif,.doc,.docx,.xls,.xlsx,.csv,.txt,.ppt,.pptx,.zip', col: 12, help: 'Up to 10 MB: PDF, image, Word, Excel, PowerPoint, text, CSV or zip.' },
            { name: 'title', label: 'Title', type: 'text', maxlength: 200, col: 12, help: 'Leave empty to use the file name.' },
            { name: 'category', label: 'Category', type: 'text', maxlength: 80, col: 6, placeholder: 'Contracts, policies...', hidden: Boolean(link) },
            { name: 'description', label: 'Description', type: 'text', maxlength: 500, col: link ? 12 : 6 },
        ],
        onSubmit: function (values) {
            const data = new FormData();
            data.append('file', values.file);
            ['title', 'category', 'description'].forEach(function (key) { if (values[key]) data.append(key, values[key]); });
            if (link) { data.append('link_type', link.type); data.append('link_id', link.id); data.append('link_url', window.location.pathname); }
            return DRP.upload('POST', DRP.ctx.urls.core_files, data);
        },
        onSuccess: function () { DRP.toast('File uploaded.'); done(); },
    });
    return categories;
};

DRP.openVersionForm = function (file, done) {
    DRP.openForm({
        title: 'New version of ' + file.title, submitText: 'Upload version', size: 'md',
        fields: [
            { name: 'file', label: 'File', type: 'file', required: true, accept: '.pdf,.png,.jpg,.jpeg,.webp,.gif,.doc,.docx,.xls,.xlsx,.csv,.txt,.ppt,.pptx,.zip', col: 12, help: 'The current version stays available in the history.' },
            { name: 'note', label: 'What changed', type: 'text', maxlength: 255, col: 12 },
        ],
        onSubmit: function (values) {
            const data = new FormData();
            data.append('file', values.file);
            if (values.note) data.append('note', values.note);
            return DRP.upload('POST', DRP.ctx.urls.core_files + file.id + '/versions/', data);
        },
        onSuccess: function () { DRP.toast('New version uploaded.'); done(); },
    });
};

DRP.openFileDetails = async function (file, done) {
    const [ok, result] = await DRP.request('GET', DRP.ctx.urls.core_files + file.id + '/');
    if (!ok) { DRP.toast(DRP.errorText(result), 'danger'); return; }
    const detail = result.data;
    const canEdit = detail.uploaded_by === DRP.ctx.user.id || DRP.can('core.document.manage');
    DRP.openForm({
        title: detail.title, submitText: 'Save changes', size: 'lg', hideSubmit: !canEdit,
        values: { title: detail.title, category: detail.category, description: detail.description },
        fields: [
            { name: 'title', label: 'Title', type: 'text', required: true, maxlength: 200, col: 6, disabled: !canEdit },
            { name: 'category', label: 'Category', type: 'text', maxlength: 80, col: 6, disabled: !canEdit },
            { name: 'description', label: 'Description', type: 'text', maxlength: 500, col: 12, disabled: !canEdit },
            { type: 'heading', label: 'Versions' },
            { type: 'content', render: function () {
                return DRP.el('div', { class: 'drp-table-wrap' }, DRP.el('table', { class: 'table align-middle mb-0' }, [
                    DRP.el('thead', {}, DRP.el('tr', {}, ['Version', 'File', 'Size', 'Uploaded', 'Note'].map(function (h) { return DRP.el('th', { scope: 'col', text: h }); }))),
                    DRP.el('tbody', {}, detail.versions.map(function (v) {
                        return DRP.el('tr', {}, [DRP.el('td', { text: 'v' + v.number + (v.number === detail.version ? ' (current)' : '') }),
                            DRP.el('td', {}, DRP.el('a', { href: v.download_url, text: v.original_name })), DRP.el('td', { text: DRP.fileSize(v.size) }),
                            DRP.el('td', { class: 'text-nowrap', text: DRP.fmt.datetime(v.created_at) + ' · ' + v.uploaded_by_name }), DRP.el('td', { text: v.note || '' })]);
                    })),
                ]));
            } },
        ],
        onSubmit: function (body) { return DRP.request('PUT', DRP.ctx.urls.core_files + file.id + '/', { title: body.title, category: body.category || '', description: body.description || '' }); },
        onSuccess: function () { DRP.toast('Document updated.'); done(); },
    });
};

DRP.deleteFile = async function (file, done) {
    const confirmed = await DRP.confirm({ title: 'Delete ' + file.title + '?', message: 'The file and every version of it are removed for good.', confirmText: 'Delete', danger: true });
    if (!confirmed) return;
    const [ok, result] = await DRP.request('DELETE', DRP.ctx.urls.core_files + file.id + '/');
    if (ok) { DRP.toast('Document deleted.'); done(); } else { DRP.toast(DRP.errorText(result), 'danger'); }
};

// ---- Attachments on a record --------------------------------------------------------------
// Fills `container` with the files attached to a record, and the buttons to add and manage them.
DRP.attachments = async function (container, link) {
    container.replaceChildren();
    const onTask = link.type === 'core-api/tasks';                 // being on a task is enough to use its files
    if (!DRP.can(onTask ? 'core.task.view' : 'core.document.view')) return;
    const [ok, result] = await DRP.request('GET', DRP.url(DRP.ctx.urls.core_files, { link_type: link.type, link_id: link.id, page_size: 50 }));
    if (!ok) return;
    const reload = function () { DRP.attachments(container, link); };
    const rows = result.data.results;
    const canUpload = onTask ? DRP.can('core.task.view') : DRP.can('core.document.upload');

    const body = rows.length ? DRP.el('div', { class: 'drp-table-wrap' }, DRP.el('table', { class: 'table align-middle mb-0' }, [
        DRP.el('thead', {}, DRP.el('tr', {}, ['File', 'Size', 'Added', ''].map(function (h) { return DRP.el('th', { scope: 'col', text: h }); }))),
        DRP.el('tbody', {}, rows.map(function (f) {
            const mine = f.uploaded_by === DRP.ctx.user.id || DRP.can('core.document.manage');
            return DRP.el('tr', {}, [
                DRP.el('td', {}, DRP.el('div', {}, [DRP.el('a', { class: 'drp-cell-title', href: f.download_url, text: f.title }),
                    DRP.el('span', { class: 'drp-cell-sub', text: f.original_name + (f.version > 1 ? ' · version ' + f.version : '') })])),
                DRP.el('td', { class: 'text-nowrap', text: DRP.fileSize(f.size) }),
                DRP.el('td', { class: 'text-nowrap', text: DRP.fmt.dateOnly(f.created_at) + ' · ' + f.uploaded_by_name }),
                DRP.el('td', { class: 'text-end text-nowrap' }, [
                    DRP.el('button', { type: 'button', class: 'btn btn-icon', title: 'Details and versions', 'aria-label': 'Details of ' + f.title, onClick: function () { DRP.openFileDetails(f, reload); } }, DRP.icon('history')),
                    canUpload ? DRP.el('button', { type: 'button', class: 'btn btn-icon', title: 'Upload a new version', 'aria-label': 'New version of ' + f.title, onClick: function () { DRP.openVersionForm(f, reload); } }, DRP.icon('plus')) : null,
                    mine ? DRP.el('button', { type: 'button', class: 'btn btn-icon is-danger', title: 'Delete', 'aria-label': 'Delete ' + f.title, onClick: function () { DRP.deleteFile(f, reload); } }, DRP.icon('x')) : null,
                ]),
            ]);
        })),
    ])) : DRP.el('div', { class: 'card-body' }, DRP.el('p', { class: 'text-muted small mb-0', text: 'No files attached.' }));

    container.append(DRP.el('div', { class: 'card mt-4' }, [
        DRP.el('div', { class: 'card-header d-flex align-items-center justify-content-between' }, [
            DRP.el('span', { text: 'Attachments' }),
            canUpload ? DRP.el('button', { type: 'button', class: 'btn btn-sm btn-outline-secondary', onClick: function () { DRP.openUploadForm({ link: link }, reload); } }, [DRP.icon('plus'), ' Attach a file']) : null]),
        body]));
};

window.addEventListener('load', function () { DRP.bell.init(); });
