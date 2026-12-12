// Document numbering: how the number of each kind of document looks, for the company and for branches that need their own.
let numberingTable = null;
const SEPARATORS = [{ value: '-', label: 'Dash ( - )' }, { value: '/', label: 'Slash ( / )' }, { value: '.', label: 'Dot ( . )' }];

function NumberingInit() {
    const canManage = DRP.can('core.settings.update');
    const addBtn = canManage ? DRP.el('button', { type: 'button', class: 'btn btn-primary', onClick: function () { openNumberingForm(null, true); } }, [DRP.icon('plus'), ' Branch numbering']) : null;
    numberingTable = new DRP.DataTable({
        el: '#numbering-table', url: DRP.ctx.urls.org_numbering, searchPlaceholder: 'Search documents', pageSize: 100, noExport: true,
        toolbarActions: addBtn ? [addBtn] : [],
        columns: [
            { key: 'label', label: 'Document', render: function (row) { return DRP.el('span', { class: 'drp-cell-title', text: row.label }); } },
            { key: 'scope', label: 'Applies to', render: function (row) { return row.branch ? DRP.badge(row.scope, 'primary') : DRP.el('span', { class: 'text-muted', text: row.scope }); } },
            { key: 'example', label: 'Next number will be', render: function (row) {
                return DRP.el('span', {}, [DRP.el('span', { class: 'font-monospace fw-semibold', text: row.example }), row.custom ? ' ' : '', row.custom ? DRP.badge('Custom') : null]);
            } },
            { key: 'last_number', label: 'Last used', class: 'drp-num', render: function (row) { return row.last_number ? String(row.last_number) : '—'; } },
        ],
        actions: function (row) {
            return [
                { label: 'Change numbering', icon: 'edit', hidden: !canManage, onClick: function (r) { openNumberingForm(r, false); } },
                { label: row.branch ? 'Remove this branch numbering' : 'Back to the standard format', icon: 'rotate-ccw', danger: true, hidden: !canManage || !row.custom, onClick: resetNumbering },
            ];
        },
        empty: { title: 'No documents to number', text: 'Switch on a module to see its documents here.' },
    });
}

async function openNumberingForm(row, branchMode) {
    const editing = row !== null;
    const branches = await DRP.optionsFrom(DRP.ctx.urls.branches, { active: 'true' });
    const [, listed] = await DRP.request('GET', DRP.url(DRP.ctx.urls.org_numbering, { page_size: 100 }));
    const types = Array.from(new Map(((listed && listed.data && listed.data.results) || []).map(function (r) { return [r.doc_type, r.label]; })).entries())
        .map(function (pair) { return { value: pair[0], label: pair[1] }; });
    DRP.openForm({
        title: editing ? 'Numbering for ' + row.label + (row.branch ? ' (' + row.scope + ')' : '') : 'Numbering for a branch',
        submitText: 'Save numbering', size: 'lg',
        values: editing ? { doc_type: row.doc_type, branch: row.branch, prefix: row.prefix, suffix: row.suffix, separator: row.separator, width: row.width,
            include_year: row.include_year, restart_yearly: row.restart_yearly } : { separator: '-', width: 5, include_year: true, restart_yearly: true },
        fields: [
            { name: 'doc_type', label: 'Document', type: 'select', required: true, options: types, disabled: editing, col: 6, placeholder: 'Choose a document' },
            { name: 'branch', label: 'Branch', type: 'select', required: branchMode, options: branches, disabled: editing || !branchMode, col: 6,
                placeholder: branchMode ? 'Choose a branch' : 'All branches', help: editing ? '' : 'Used for documents made by people who work in this branch only.' },
            { name: 'prefix', label: 'Starts with', type: 'text', maxlength: 12, col: 4, help: 'For example PO or INV.' },
            { name: 'suffix', label: 'Ends with', type: 'text', maxlength: 12, col: 4, help: 'For example /HQ. Optional.' },
            { name: 'separator', label: 'Separator', type: 'select', options: SEPARATORS, col: 4, placeholder: 'None' },
            { name: 'width', label: 'Digits in the number', type: 'number', min: 1, max: 10, col: 4, help: '5 gives 00001.' },
            { name: 'next_number', label: 'Next number', type: 'number', min: 1, col: 4, help: editing ? 'Last used: ' + (row.last_number || 'none') + '. It can only go up.' : 'Leave empty to carry on from 1.' },
            { name: 'include_year', label: 'Show the year in the number', type: 'checkbox', col: 6 },
            { name: 'restart_yearly', label: 'Start again at 1 every year', type: 'checkbox', col: 6 },
        ],
        onSubmit: function (body) {
            const payload = Object.assign({}, body, { branch_id: body.branch || null, separator: body.separator || '' });
            delete payload.branch;
            if (editing) payload.doc_type = row.doc_type;
            return editing && row.id ? DRP.request('PUT', DRP.ctx.urls.org_numbering + row.id + '/', payload) : DRP.request('POST', DRP.ctx.urls.org_numbering, payload);
        },
        onSuccess: function () { DRP.toast('Numbering saved. New documents follow it.'); numberingTable.reload(); },
    });
}

async function resetNumbering(row) {
    const confirmed = await DRP.confirm({
        title: row.branch ? 'Remove this branch numbering?' : 'Go back to the standard format?',
        message: 'New ' + row.label.toLowerCase() + ' numbers will ' + (row.branch ? 'follow the company-wide format again.' : 'use the built-in format again.') + ' Numbers already issued do not change, and counting carries on.',
        confirmText: 'Yes, change it',
    });
    if (!confirmed) return;
    const [ok, result] = await DRP.request('DELETE', DRP.ctx.urls.org_numbering + row.id + '/');
    if (!ok) { DRP.toast(DRP.errorText(result), 'danger'); return; }
    DRP.toast('Numbering updated.');
    numberingTable.reload();
}
