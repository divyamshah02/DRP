async function DocumentsInit() {
    const canUpload = DRP.can('core.document.upload');
    let table = null;
    const reload = function () { table.reload(); };
    const [, categories] = await DRP.request('GET', DRP.ctx.urls.core_files + 'categories/');
    table = new DRP.DataTable({
        el: '#documents-table', url: DRP.ctx.urls.core_files, searchPlaceholder: 'Search title, file name or record', pageSize: 15,
        toolbarActions: canUpload ? [DRP.el('button', { type: 'button', class: 'btn btn-primary', onClick: function () { DRP.openUploadForm({}, reload); } }, [DRP.icon('plus'), ' Add a document'])] : [],
        filters: [
            { key: 'kind', label: 'Everything', options: [{ value: 'library', label: 'Company library' }, { value: 'attached', label: 'Attached to records' }] },
            { key: 'category', label: 'All categories', options: ((categories && categories.data) || []).map(function (c) { return { value: c, label: c }; }) },
        ],
        columns: [
            { key: 'title', label: 'Document', render: function (f) {
                return DRP.el('div', {}, [DRP.el('a', { class: 'drp-cell-title', href: f.download_url, text: f.title }),
                    DRP.el('span', { class: 'drp-cell-sub', text: f.original_name + (f.version > 1 ? ' · version ' + f.version : '') })]);
            } },
            { key: 'category', label: 'Category', render: function (f) { return f.category || '—'; } },
            { key: 'link_label', label: 'Attached to', render: function (f) {
                if (!f.link_type) return DRP.badge('Company library');
                return f.link_url ? DRP.el('a', { href: f.link_url, text: f.link_label }) : f.link_label;
            } },
            { key: 'size', label: 'Size', class: 'text-nowrap', render: function (f) { return DRP.fileSize(f.size); }, export: function (f) { return f.size; } },
            { key: 'uploaded_by_name', label: 'Added by' },
            { key: 'created_at', label: 'Added', class: 'text-nowrap', render: function (f) { return DRP.fmt.dateOnly(f.created_at); } },
        ],
        actions: function (row) {
            const mine = row.uploaded_by === DRP.ctx.user.id || DRP.can('core.document.manage');
            return [
                { label: 'Details and versions', icon: 'history', onClick: function () { DRP.openFileDetails(row, reload); } },
                { label: 'Upload a new version', icon: 'plus', hidden: !canUpload, onClick: function () { DRP.openVersionForm(row, reload); } },
                { label: 'Delete', icon: 'x', danger: true, hidden: !mine, onClick: function () { DRP.deleteFile(row, reload); } },
            ];
        },
        empty: { title: 'No documents yet', text: 'Keep contracts, policies and anything else your team needs in one place. Files attached to invoices, orders and employees show here too.',
                 actionLabel: canUpload ? 'Add a document' : null, onAction: function () { DRP.openUploadForm({}, reload); } },
    });
}
