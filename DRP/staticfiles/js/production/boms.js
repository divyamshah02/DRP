const BOM_API = () => DRP.ctx.urls.prod_boms;

function BomsListInit() {
    const canManage = DRP.can('production.bom.manage');
    new DRP.DataTable({
        el: '#boms-table', url: BOM_API(), searchPlaceholder: 'Search code, name or item', defaultOrdering: 'name',
        toolbarActions: canManage ? [DRP.el('a', { class: 'btn btn-primary', href: '/production/bom-form/' }, [DRP.icon('plus'), ' New bill of materials'])] : [],
        filters: [{ key: 'active', label: 'All statuses', options: [{ value: 'true', label: 'Active' }, { value: 'false', label: 'Inactive' }] }],
        columns: [
            { key: 'name', label: 'Bill of materials', sort: 'name', render: function (row) {
                return DRP.el('div', {}, [DRP.el('a', { class: 'drp-cell-title', href: '/production/boms/' + row.id + '/', text: row.name }), DRP.el('span', { class: 'drp-cell-sub font-monospace', text: row.code })]);
            } },
            { key: 'item', label: 'Makes', render: function (row) { return DRP.el('div', {}, [DRP.el('span', { text: row.item_name }), DRP.el('span', { class: 'drp-cell-sub font-monospace', text: row.item_sku })]); } },
            { key: 'output_quantity', label: 'Per batch', class: 'drp-num', render: function (row) { return DRP.fmt.quantity(row.output_quantity) + ' ' + row.unit; } },
            { key: 'line_count', label: 'Materials', class: 'drp-num' },
            { key: 'active', label: 'Status', render: DRP.activeBadge },
        ],
        empty: { title: 'No bills of materials yet', text: 'A bill of materials lists what goes into one batch of a finished item.',
                 actionLabel: canManage ? 'New bill of materials' : null, onAction: function () { window.location.href = '/production/bom-form/'; } },
    });
}

function BomDetailInit(id) {
    new DRP.DocumentDetail({
        api: BOM_API(), id: id, backUrl: '/production/boms/', backLabel: 'Bills of materials',
        eyebrow: function (doc) { return 'Bill of materials · ' + doc.code; },
        title: function (doc) { return doc.name; },
        status: function (doc) { return DRP.activeBadge(doc); },
        facts: function (doc) { return [['Makes', doc.item_name + ' (' + doc.item_sku + ')'], ['Per batch', DRP.fmt.quantity(doc.output_quantity) + ' ' + doc.unit]]; },
        lineColumns: [
            { label: 'Material', render: function (l) { return DRP.el('div', {}, [DRP.el('span', { class: 'drp-cell-title', text: l.item_name }), DRP.el('span', { class: 'drp-cell-sub font-monospace', text: l.item_sku })]); } },
            { label: 'Quantity', class: 'drp-num text-nowrap', render: function (l) { return DRP.fmt.quantity(l.quantity) + ' ' + l.unit; } },
            { label: 'Scrap allowance', class: 'drp-num', render: function (l) { return Number(l.scrap_percent) ? Number(l.scrap_percent) + '%' : ''; } },
            { label: 'Remarks', render: function (l) { return l.remarks; } },
        ],
        notes: function (doc) { return doc.notes; },
        actions: function (doc) {
            return [
                { label: 'Edit', icon: 'edit', href: '/production/bom-form/?id=' + doc.id, show: DRP.can('production.bom.manage') },
                { label: 'Create work order', icon: 'factory', kind: 'primary', href: '/production/work-orders/?new=' + doc.id, show: doc.active && DRP.can('production.workorder.manage') },
                { label: 'Deactivate', icon: 'ban', kind: 'danger', show: doc.active && DRP.can('production.bom.manage'),
                  run: function () { return DRP.request('DELETE', BOM_API() + id + '/'); }, success: 'Deactivated.',
                  confirm: { title: 'Deactivate ' + doc.name + '?', message: 'New work orders cannot use it. Existing ones are not affected.', danger: true } },
                { label: 'Reactivate', icon: 'rotate-ccw', show: !doc.active && DRP.can('production.bom.manage'),
                  run: function () { return DRP.request('PUT', BOM_API() + id + '/', { active: true }); }, success: 'Reactivated.' },
            ];
        },
        related: [{
            title: 'Work orders', show: function () { return DRP.can('production.workorder.view'); },
            load: function (doc) { return DRP.fetchOptions(DRP.ctx.urls.prod_orders, { bom: doc.id }); },
            columns: [
                { label: 'Work order', render: function (r) { return DRP.docLink(r.number, '/production/work-orders/' + r.id + '/'); } },
                { label: 'Quantity', class: 'drp-num', render: function (r) { return DRP.fmt.quantity(r.quantity) + ' ' + r.unit; } },
                { label: 'Made', class: 'drp-num', render: function (r) { return DRP.fmt.quantity(r.produced_quantity); } },
                { label: 'Status', render: function (r) { return DRP.statusBadge(r.status, r.status_label, { released: 'primary', in_progress: 'warning', completed: 'success' }); } },
            ],
        }],
    });
}

function itemLookupField(name, label, col, initial, required) {
    return {
        name: name, label: label, type: 'lookup', required: required !== false, col: col,
        lookup: { url: DRP.ctx.urls.inv_items, params: function () { return { active: 'true' }; }, labelOf: function (r) { return r.sku + ' · ' + r.name; }, subOf: function (r) { return r.unit; } },
        value: initial,
    };
}

function BomFormInit(id) {
    new DRP.DocumentFormPage({
        api: BOM_API(), id: id, backUrl: '/production/boms/',
        detailUrl: function (doc) { return '/production/boms/' + doc.id + '/'; },
        heading: function (doc) { return doc ? 'Edit ' + doc.name : 'New bill of materials'; },
        subtitle: 'List what goes into one batch of the finished item.',
        header: function (context, doc) {
            return [
                itemLookupField('item_id', 'Finished item', 4, doc ? { id: doc.item, label: doc.item_sku + ' · ' + doc.item_name } : null),
                { name: 'name', label: 'Name', type: 'text', maxlength: 200, col: 4, help: 'Left empty, the item name is used.' },
                { name: 'output_quantity', label: 'Makes (per batch)', type: 'number', step: '0.001', min: '0.001', required: true, col: 2 },
                { name: 'notes', label: 'Notes', type: 'textarea', col: 12, maxlength: 2000 },
            ];
        },
        headerValues: function (doc) { return doc ? { name: doc.name, output_quantity: Number(doc.output_quantity), notes: doc.notes } : { output_quantity: 1 }; },
        lineColumns: function () {
            return [
                Object.assign(itemLookupField('item_id', 'Material', 0, null), { type: 'lookup', width: '16rem', col: undefined }),
                { name: 'quantity', label: 'Quantity per batch', type: 'number', step: '0.0001', min: '0', required: true, class: 'drp-num', width: '9rem' },
                { name: 'scrap_percent', label: 'Scrap %', type: 'number', step: '0.01', min: '0', max: '100', class: 'drp-num', width: '6rem' },
                { name: 'remarks', label: 'Remarks', type: 'text', maxlength: 255, width: '12rem' },
            ];
        },
        lines: function (doc) {
            if (!doc) return [{}];
            return doc.lines.map(function (l) {
                const record = { id: l.item, sku: l.item_sku, name: l.item_name, unit: l.unit };
                return { item_id: Object.assign({ label: l.item_sku + ' · ' + l.item_name, record: record }, record), quantity: Number(l.quantity), scrap_percent: Number(l.scrap_percent) || null, remarks: l.remarks };
            });
        },
        toPayload: function (header, lines) {
            const payload = { name: header.name, item_id: header.item_id, output_quantity: header.output_quantity, notes: header.notes,
                              lines: lines.map(function (l) { return { item_id: l.item_id, quantity: l.quantity, scrap_percent: l.scrap_percent || 0, remarks: l.remarks || '' }; }) };
            return payload;
        },
        saveLabel: 'Save',
        buttons: [],
    });
}
