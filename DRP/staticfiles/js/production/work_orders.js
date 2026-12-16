const WO_API = () => DRP.ctx.urls.prod_orders;
const WO_BADGES = { released: 'primary', in_progress: 'warning', completed: 'success' };

function woBadge(row) {
    const badges = [DRP.statusBadge(row.status, row.status_label, WO_BADGES)];
    if (row.is_late) badges.push(DRP.badge('Late', 'danger'));
    return DRP.el('span', { class: 'd-inline-flex gap-1 flex-wrap' }, badges);
}

async function openWorkOrderForm(doc, presetBom, presetReference) {
    const [boms, warehouses] = await Promise.all([
        DRP.optionsFrom(DRP.ctx.urls.prod_boms, { active: 'true' }, function (b) { return b.name + ' (' + b.code + ')'; }),
        DRP.optionsFrom(DRP.ctx.urls.inv_warehouses, { active: 'true' }),
    ]);
    if (!boms.length) { DRP.toast('Create a bill of materials first.', 'danger'); return; }
    const editing = Boolean(doc);
    DRP.openForm({
        title: editing ? 'Edit ' + doc.number : 'New work order', submitText: editing ? 'Save changes' : 'Create work order', size: 'lg',
        values: editing ? { bom_id: doc.bom, quantity: Number(doc.quantity), planned_start: doc.planned_start, due_date: doc.due_date, source_warehouse_id: doc.source_warehouse,
                            target_warehouse_id: doc.target_warehouse, reference: doc.reference, notes: doc.notes }
                        : { bom_id: presetBom || null, reference: presetReference || '', planned_start: new Date().toLocaleDateString('en-CA'), source_warehouse_id: warehouses.length === 1 ? warehouses[0].value : null },
        fields: [
            { name: 'bom_id', label: 'Bill of materials', type: 'select', options: boms, required: true, col: 8 },
            { name: 'quantity', label: 'How many to make', type: 'number', step: '0.001', min: '0.001', required: true, col: 4 },
            { name: 'source_warehouse_id', label: 'Take materials from', type: 'select', options: warehouses, required: true, col: 6 },
            { name: 'target_warehouse_id', label: 'Put finished goods in', type: 'select', options: warehouses, col: 6, help: 'Same as the materials warehouse if left empty.' },
            { name: 'planned_start', label: 'Start', type: 'date', col: 4 },
            { name: 'due_date', label: 'Due', type: 'date', col: 4 },
            { name: 'reference', label: 'Reference', type: 'text', maxlength: 100, col: 4, placeholder: 'For example a sales order' },
            { name: 'notes', label: 'Notes', type: 'textarea', col: 12, maxlength: 2000 },
        ],
        onSubmit: function (body) {
            body.bom_id = Number(body.bom_id);
            ['planned_start', 'due_date'].forEach(function (key) { if (!body[key]) body[key] = null; });
            if (!body.target_warehouse_id) body.target_warehouse_id = body.source_warehouse_id;
            return editing ? DRP.request('PUT', WO_API() + doc.id + '/', body) : DRP.request('POST', WO_API(), body);
        },
        onSuccess: function (result) {
            DRP.toast(editing ? 'Work order updated.' : 'Work order created.');
            window.location.href = '/production/work-orders/' + result.data.id + '/';
        },
    });
}

function WorkOrdersListInit() {
    const canManage = DRP.can('production.workorder.manage');
    const params = new URLSearchParams(window.location.search);
    const preset = params.get('new');
    const presetReference = params.get('reference');
    new DRP.DataTable({
        el: '#work-orders-table', url: WO_API(), searchPlaceholder: 'Search number, item or reference', defaultOrdering: '-date',
        toolbarActions: canManage ? [DRP.el('button', { type: 'button', class: 'btn btn-primary', onClick: function () { openWorkOrderForm(null); } }, [DRP.icon('plus'), ' New work order'])] : [],
        filters: [
            { key: 'status', label: 'All statuses', options: [{ value: 'draft', label: 'Draft' }, { value: 'released', label: 'Released' }, { value: 'in_progress', label: 'In progress' }, { value: 'completed', label: 'Completed' }, { value: 'cancelled', label: 'Cancelled' }] },
            { key: 'late', label: 'All due dates', options: [{ value: 'true', label: 'Late only' }] },
            { key: 'date_from', label: 'Start from', type: 'date' },
            { key: 'date_to', label: 'Start to', type: 'date' },
        ],
        columns: [
            { key: 'number', label: 'Number', sort: 'number', class: 'text-nowrap', render: function (row) { return DRP.docLink(row.number, '/production/work-orders/' + row.id + '/'); } },
            { key: 'item', label: 'Making', render: function (row) { return DRP.el('div', {}, [DRP.el('span', { text: row.item_name }), DRP.el('span', { class: 'drp-cell-sub font-monospace', text: row.item_sku })]); } },
            { key: 'quantity', label: 'Quantity', class: 'drp-num text-nowrap', render: function (row) { return DRP.fmt.quantity(row.quantity) + ' ' + row.unit; } },
            { key: 'produced_quantity', label: 'Made', class: 'drp-num', render: function (row) { return Number(row.produced_quantity) ? DRP.fmt.quantity(row.produced_quantity) : '—'; } },
            { key: 'due_date', label: 'Due', sort: 'date', class: 'text-nowrap', render: function (row) { return row.due_date ? DRP.fmt.dateOnly(row.due_date) : '—'; } },
            { key: 'status', label: 'Status', render: woBadge },
            { key: 'created_by_name', label: 'Created by' },
        ],
        empty: { title: 'No work orders yet', text: 'A work order makes a quantity of an item from a bill of materials.', actionLabel: canManage ? 'New work order' : null, onAction: function () { openWorkOrderForm(null); } },
    });
    if (canManage && ((preset && /^\d+$/.test(preset)) || presetReference)) openWorkOrderForm(null, preset && /^\d+$/.test(preset) ? Number(preset) : null, presetReference);
}

function WorkOrderDetailInit(id) {
    const post = function (action) { return function () { return DRP.request('POST', WO_API() + id + '/' + action + '/', {}); }; };
    let page = null;

    const issueForm = function (doc) {
        const open = doc.lines.filter(function (l) { return Number(l.outstanding) > 0; });
        const fields = [];
        const values = {};
        open.forEach(function (l) {
            fields.push({ name: 'qty_' + l.id, label: l.item_name + ' (' + l.unit + ')', type: 'number', step: '0.001', min: '0', col: l.track_batches ? 6 : 12,
                          help: 'Up to ' + DRP.fmt.quantity(l.outstanding) + ' still to issue, ' + DRP.fmt.quantity(l.on_hand) + ' in stock.' });
            if (l.track_batches) fields.push({ name: 'batch_' + l.id, label: 'Batch', type: 'text', maxlength: 50, col: 6, required: false });
            values['qty_' + l.id] = Number(l.outstanding);
        });
        DRP.openForm({
            title: 'Issue materials to ' + doc.number, submitText: 'Issue materials', size: 'lg', values: values, fields: fields,
            onSubmit: function (body) {
                const lines = open.map(function (l) {
                    return { line_id: l.id, quantity: body['qty_' + l.id] || 0, batch_number: body['batch_' + l.id] || '' };
                }).filter(function (l) { return l.quantity > 0; });
                return DRP.request('POST', WO_API() + id + '/issue/', { lines: lines });
            },
            onSuccess: function () { DRP.toast('Materials issued.'); page.load(); },
        });
    };

    const outputForm = function (doc) {
        const left = Number(doc.quantity) - Number(doc.produced_quantity) - Number(doc.scrapped_quantity);
        DRP.openForm({
            title: 'Record output for ' + doc.number, submitText: 'Record output', size: 'md',
            values: { quantity: left },
            fields: [
                { name: 'quantity', label: 'Good ' + doc.unit + ' made', type: 'number', step: '0.001', min: '0', col: 6, help: DRP.fmt.quantity(left) + ' left to make.' },
                { name: 'scrap', label: 'Scrapped', type: 'number', step: '0.001', min: '0', col: 6, help: 'Spoiled units. Their cost is written off.' },
                { name: 'batch_number', label: 'Batch', type: 'text', maxlength: 50, col: 6, hidden: !doc.item_track_batches },
                { name: 'expiry_date', label: 'Expiry', type: 'date', col: 6, hidden: !doc.item_track_batches },
            ],
            onSubmit: function (body) { if (!body.expiry_date) delete body.expiry_date; return DRP.request('POST', WO_API() + id + '/output/', body); },
            onSuccess: function () { DRP.toast('Output recorded.'); page.load(); },
        });
    };

    page = new DRP.DocumentDetail({
        api: WO_API(), id: id, backUrl: '/production/work-orders/', backLabel: 'Work orders',
        eyebrow: function (doc) { return 'Work order · ' + doc.bom_code; },
        title: function (doc) { return doc.number; },
        status: woBadge,
        facts: function (doc) {
            return [['Making', doc.item_name + ' (' + doc.item_sku + ')'], ['Quantity', DRP.fmt.quantity(doc.quantity) + ' ' + doc.unit],
                    ['Made', DRP.fmt.quantity(doc.produced_quantity) + (Number(doc.scrapped_quantity) ? ' (+ ' + DRP.fmt.quantity(doc.scrapped_quantity) + ' scrapped)' : '')],
                    ['Start', doc.planned_start ? DRP.fmt.dateOnly(doc.planned_start) : ''], ['Due', doc.due_date ? DRP.fmt.dateOnly(doc.due_date) : ''],
                    ['Materials from', doc.source_warehouse_name], ['Finished goods to', doc.target_warehouse_name],
                    ['Reference', doc.reference], ['Created by', doc.created_by_name]];
        },
        lineColumns: [
            { label: 'Material', render: function (l) { return DRP.el('div', {}, [DRP.el('span', { class: 'drp-cell-title', text: l.item_name }), DRP.el('span', { class: 'drp-cell-sub font-monospace', text: l.item_sku })]); } },
            { label: 'Required', class: 'drp-num text-nowrap', render: function (l) { return DRP.fmt.quantity(l.required_quantity) + ' ' + l.unit; } },
            { label: 'Issued', class: 'drp-num', render: function (l) { return Number(l.issued_quantity) ? DRP.fmt.quantity(l.issued_quantity) : '—'; } },
            { label: 'Still to issue', class: 'drp-num', render: function (l) { return Number(l.outstanding) > 0 ? DRP.fmt.quantity(l.outstanding) : '—'; } },
            { label: 'In stock', class: 'drp-num', render: function (l, doc) {
                const short = Number(l.outstanding) > Number(l.on_hand);
                return ['draft', 'released', 'in_progress'].includes(doc.status) && Number(l.outstanding) > 0
                    ? DRP.el('span', { class: short ? 'text-danger fw-semibold' : '', text: DRP.fmt.quantity(l.on_hand) }) : '';
            } },
            { label: 'Cost', class: 'drp-num', render: function (l) { return Number(l.issued_cost) ? DRP.fmt.money(l.issued_cost) : ''; } },
        ],
        totals: function (doc) {
            const rows = [['Material cost', DRP.fmt.money(doc.material_cost)]];
            if (Number(doc.produced_quantity)) rows.push(['Cost per unit made', DRP.fmt.cost(doc.unit_cost)]);
            return rows;
        },
        notes: function (doc) { return doc.notes; },
        actions: function (doc) {
            const open = ['released', 'in_progress'].includes(doc.status);
            return [
                { label: 'Edit', icon: 'edit', show: doc.status === 'draft' && DRP.can('production.workorder.manage'), run: function () { openWorkOrderForm(doc); return Promise.resolve([false, { cancelled: true }]); } },
                { label: 'Release', icon: 'check', kind: 'primary', show: doc.status === 'draft' && DRP.can('production.workorder.release'), run: post('release'), success: 'Work order released.',
                  confirm: { title: 'Release ' + doc.number + '?', message: 'Materials can then be issued. The quantity can no longer be changed.', confirmText: 'Release' } },
                { label: 'Issue materials', icon: 'box', kind: 'primary', show: open && doc.lines.some(function (l) { return Number(l.outstanding) > 0; }) && DRP.can('production.workorder.issue'),
                  run: function () { issueForm(doc); return Promise.resolve([false, { cancelled: true }]); } },
                { label: 'Record output', icon: 'factory', kind: 'primary', show: doc.status === 'in_progress' && DRP.can('production.workorder.output'),
                  run: function () { outputForm(doc); return Promise.resolve([false, { cancelled: true }]); } },
                { label: 'Complete', icon: 'check-circle', show: doc.status === 'in_progress' && Number(doc.produced_quantity) > 0 && DRP.can('production.workorder.output'), run: post('complete'), success: 'Work order completed.',
                  confirm: { title: 'Complete ' + doc.number + '?', message: 'Nothing more can be issued or recorded. Material cost that did not end up in finished goods is written off.', confirmText: 'Complete' } },
                { label: 'Print', icon: 'printer', run: function () { DRP.printDocument('production.workorder', doc.id); return Promise.resolve([false, { cancelled: true }]); } },
                { label: 'Cancel', icon: 'x', kind: 'danger', show: ['draft', 'released'].includes(doc.status) && !doc.events.length && DRP.can('production.workorder.release'), run: post('cancel'), success: 'Work order cancelled.',
                  confirm: { title: 'Cancel ' + doc.number + '?', message: 'This cannot be undone.', danger: true } },
            ];
        },
        related: [{
            title: 'History', load: async function (doc) { return doc.events; },
            columns: [
                { label: 'Date', render: function (e) { return DRP.fmt.dateOnly(e.event_date); } },
                { label: 'What happened', render: function (e) { return e.summary; } },
                { label: 'Stock entry', render: function (e) { return e.stock_entry_number && DRP.can('inventory.entry.view') ? DRP.docLink(e.stock_entry_number, '/inventory/entries/' + e.stock_entry + '/') : e.stock_entry_number; } },
                { label: 'By', render: function (e) { return e.created_by_name; } },
                { label: 'Cost', class: 'drp-num', render: function (e) { return Number(e.cost) ? DRP.fmt.money(e.cost) : ''; } },
            ],
        }],
    });
}
