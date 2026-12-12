const AST_API = () => DRP.ctx.urls.hr_assets;

function assetBadge(row) { return DRP.statusBadge(row.status, row.status_label); }

// Records one movement (assign, return, transfer, repair...). `kind` picks the form and the endpoint.
const MOVES = {
    assign: { title: 'Assign', path: 'assign', employee: true, help: 'Who is taking it.', done: 'Asset assigned.' },
    return: { title: 'Return', path: 'return', employee: false, done: 'Asset returned.' },
    transfer: { title: 'Transfer', path: 'transfer', employee: true, help: 'Who it moves to.', done: 'Asset transferred.' },
    repair: { title: 'Send for repair', path: 'repair', employee: false, done: 'Sent for repair.' },
    repaired: { title: 'Back from repair', path: 'repaired', employee: false, done: 'Back in stock.' },
    retire: { title: 'Retire', path: 'retire', employee: false, done: 'Asset retired.' },
    lost: { title: 'Mark as lost', path: 'lost', employee: false, done: 'Marked as lost.' },
};

async function openMovementForm(asset, kind, onDone) {
    const move = MOVES[kind];
    const people = move.employee ? await DRP.optionsFrom(DRP.ctx.urls.hr_employees, { active: 'true' }, function (e) { return e.full_name + ' · ' + e.code; }) : [];
    DRP.openForm({
        title: move.title + ' ' + asset.number + ' · ' + asset.name, submitText: move.title, size: 'md',
        values: { movement_date: new Date().toLocaleDateString('en-CA') },
        fields: [
            { name: 'employee_id', label: move.help || 'Employee', type: 'select', options: people, required: true, col: 12, hidden: !move.employee },
            { name: 'movement_date', label: 'Date', type: 'date', required: true, col: 6 },
            { name: 'condition', label: 'Condition', type: 'text', maxlength: 100, col: 6, placeholder: 'New, good, scratched...' },
            { name: 'notes', label: 'Notes', type: 'text', maxlength: 255, col: 12 },
        ],
        onSubmit: function (body) { return DRP.request('POST', AST_API() + asset.id + '/' + move.path + '/', body); },
        onSuccess: function () { DRP.toast(move.done); onDone(); },
    });
}

// Which moves make sense for an asset in its current state.
function movesFor(asset) {
    const canAssign = DRP.can('hr.asset.assign');
    return {
        assign: canAssign && asset.status === 'available', return: canAssign && asset.status === 'assigned',
        transfer: canAssign && asset.status === 'assigned', repair: canAssign && ['available', 'assigned'].includes(asset.status),
        repaired: canAssign && asset.status === 'in_repair', retire: canAssign && ['available', 'in_repair'].includes(asset.status),
        lost: canAssign && ['available', 'assigned', 'in_repair'].includes(asset.status),
    };
}

async function openAssetForm(asset, onDone) {
    const categories = await DRP.optionsFrom(DRP.ctx.urls.hr_asset_categories, { active: 'true' });
    const editing = Boolean(asset);
    DRP.openForm({
        title: editing ? 'Edit ' + asset.number : 'Add an asset', submitText: editing ? 'Save changes' : 'Add asset', size: 'lg',
        values: editing ? { name: asset.name, category_id: asset.category, serial_number: asset.serial_number, make_model: asset.make_model, purchase_date: asset.purchase_date,
                            purchase_cost: Number(asset.purchase_cost), warranty_until: asset.warranty_until, notes: asset.notes } : {},
        fields: [
            { name: 'name', label: 'Name', type: 'text', required: true, maxlength: 200, col: 6, placeholder: 'For example MacBook Pro 14"' },
            { name: 'category_id', label: 'Category', type: 'select', options: categories, col: 3, help: categories.length ? '' : 'Add categories under HR setup.' },
            { name: 'serial_number', label: 'Serial number', type: 'text', maxlength: 100, col: 3 },
            { name: 'make_model', label: 'Make and model', type: 'text', maxlength: 150, col: 6 },
            { name: 'purchase_date', label: 'Bought on', type: 'date', col: 3 },
            { name: 'warranty_until', label: 'Warranty until', type: 'date', col: 3 },
            { name: 'purchase_cost', label: 'Cost', type: 'number', step: '0.01', min: '0', col: 4 },
            { name: 'notes', label: 'Notes', type: 'textarea', col: 12, maxlength: 2000 },
        ],
        onSubmit: function (body) {
            ['purchase_date', 'warranty_until'].forEach(function (key) { if (!body[key]) body[key] = null; });
            if (body.purchase_cost === null) body.purchase_cost = 0;
            return editing ? DRP.request('PUT', AST_API() + asset.id + '/', body) : DRP.request('POST', AST_API(), body);
        },
        onSuccess: function (result) { DRP.toast(editing ? 'Asset updated.' : 'Asset added.'); onDone(result.data); },
    });
}

function AssetsListInit() {
    const canManage = DRP.can('hr.asset.manage');
    let table = null;
    const reload = function () { table.reload(); };
    table = new DRP.DataTable({
        el: '#assets-table', url: AST_API(), searchPlaceholder: 'Search tag, name, serial number or holder', defaultOrdering: '-date',
        toolbarActions: [
            DRP.el('a', { class: 'btn btn-outline-secondary', href: '/hr/assets/log/' }, [DRP.icon('history'), ' Asset log']),
            canManage ? DRP.el('button', { type: 'button', class: 'btn btn-primary', onClick: function () { openAssetForm(null, reload); } }, [DRP.icon('plus'), ' Add asset']) : null,
        ].filter(Boolean),
        filters: [
            { key: 'status', label: 'All statuses', options: [{ value: 'available', label: 'Available' }, { value: 'assigned', label: 'Assigned' }, { value: 'in_repair', label: 'In repair' }, { value: 'retired', label: 'Retired' }, { value: 'lost', label: 'Lost' }] },
            { key: 'category', label: 'All categories', options: function () { return DRP.optionsFrom(DRP.ctx.urls.hr_asset_categories, {}); } },
            { key: 'employee', label: 'Held by anyone', options: function () { return DRP.optionsFrom(DRP.ctx.urls.hr_employees, {}, function (e) { return e.full_name; }); } },
        ],
        columns: [
            { key: 'number', label: 'Tag', sort: 'number', class: 'text-nowrap', render: function (row) { return DRP.docLink(row.number, '/hr/assets/' + row.id + '/'); } },
            { key: 'name', label: 'Asset', render: function (row) { return DRP.el('div', {}, [DRP.el('span', { class: 'drp-cell-title', text: row.name }), DRP.el('span', { class: 'drp-cell-sub', text: row.make_model || row.serial_number })]); } },
            { key: 'category_name', label: 'Category', render: function (row) { return row.category_name || '—'; } },
            { key: 'holder_name', label: 'With', render: function (row) {
                return row.holder ? DRP.el('a', { href: '/hr/employees/' + row.holder + '/', text: row.holder_name }) : '—';
            } },
            { key: 'warranty_until', label: 'Warranty', class: 'text-nowrap', render: function (row) {
                return row.warranty_until ? DRP.el('span', {}, [DRP.fmt.dateOnly(row.warranty_until), ' ', row.warranty_expired ? DRP.badge('Expired', 'warning') : null]) : '—';
            } },
            { key: 'status', label: 'Status', render: assetBadge },
        ],
        actions: function (row) {
            const moves = movesFor(row);
            return Object.keys(MOVES).map(function (kind) {
                return { label: MOVES[kind].title, icon: kind === 'assign' ? 'users' : 'history', hidden: !moves[kind], danger: kind === 'lost', onClick: function () { openMovementForm(row, kind, reload); } };
            });
        },
        empty: { title: 'No assets yet', text: 'Add laptops, phones and anything else you lend out, then assign them to people.', actionLabel: canManage ? 'Add asset' : null, onAction: function () { openAssetForm(null, reload); } },
    });
}

function AssetDetailInit(id) {
    let page = null;
    const movementTable = function (rows) { return rows; };
    page = new DRP.DocumentDetail({
        api: AST_API(), id: id, backUrl: '/hr/assets/', backLabel: 'Assets', hideLines: true,
        eyebrow: function (doc) { return 'Asset · ' + (doc.category_name || 'Uncategorised'); },
        title: function (doc) { return doc.number; },
        status: assetBadge,
        facts: function (doc) {
            return [['Name', doc.name], ['Make and model', doc.make_model], ['Serial number', doc.serial_number],
                    ['With', doc.holder_name ? doc.holder_name + ' (' + doc.holder_code + ')' : ''],
                    ['Bought on', doc.purchase_date ? DRP.fmt.dateOnly(doc.purchase_date) : ''],
                    ['Cost', Number(doc.purchase_cost) ? DRP.fmt.money(doc.purchase_cost) : ''],
                    ['Warranty until', doc.warranty_until ? DRP.fmt.dateOnly(doc.warranty_until) + (doc.warranty_expired ? ' (expired)' : '') : ''], ['Added by', doc.created_by_name]];
        },
        lineColumns: [],
        notes: function (doc) { return doc.notes; },
        actions: function (doc) {
            const moves = movesFor(doc);
            const move = function (kind, kindStyle) {
                return { label: MOVES[kind].title, icon: kind === 'assign' ? 'users' : 'history', kind: kindStyle, show: moves[kind],
                         run: function () { openMovementForm(doc, kind, function () { page.load(); }); return Promise.resolve([false, { cancelled: true }]); } };
            };
            return [
                { label: 'Edit', icon: 'edit', show: DRP.can('hr.asset.manage'), run: function () { openAssetForm(doc, function () { page.load(); }); return Promise.resolve([false, { cancelled: true }]); } },
                move('assign', 'primary'), move('transfer'), move('return', 'primary'), move('repair'), move('repaired', 'primary'), move('retire'), move('lost', 'danger'),
            ];
        },
        related: [{
            title: 'History', load: async function (doc) { return doc.movements; },
            columns: [
                { label: 'Date', render: function (m) { return DRP.fmt.dateOnly(m.movement_date); } },
                { label: 'What happened', render: function (m) { return DRP.badge(m.kind_label, { assigned: 'primary', returned: 'success', transferred: 'primary', repair_out: 'warning', repair_back: 'success', retired: null, lost: 'danger', added: null }[m.kind]); } },
                { label: 'From', render: function (m) { return m.from_name; } },
                { label: 'To', render: function (m) { return m.to_name; } },
                { label: 'Condition', render: function (m) { return m.condition; } },
                { label: 'Notes', render: function (m) { return m.notes; } },
                { label: 'By', render: function (m) { return m.created_by_name; } },
            ],
        }],
    });
}

function AssetLogInit() {
    new DRP.DataTable({
        el: '#asset-log-table', url: DRP.ctx.urls.hr_asset_movements, searchPlaceholder: 'Search asset, person or notes',
        filters: [
            { key: 'kind', label: 'All movements', options: [{ value: 'assigned', label: 'Assigned' }, { value: 'returned', label: 'Returned' }, { value: 'transferred', label: 'Transferred' },
                { value: 'repair_out', label: 'Sent for repair' }, { value: 'repair_back', label: 'Back from repair' }, { value: 'retired', label: 'Retired' }, { value: 'lost', label: 'Marked lost' }, { value: 'added', label: 'Added' }] },
            { key: 'employee', label: 'Anyone', options: function () { return DRP.optionsFrom(DRP.ctx.urls.hr_employees, {}, function (e) { return e.full_name; }); } },
            { key: 'date_from', label: 'From', type: 'date' }, { key: 'date_to', label: 'To', type: 'date' },
        ],
        columns: [
            { key: 'movement_date', label: 'Date', class: 'text-nowrap', render: function (m) { return DRP.fmt.dateOnly(m.movement_date); } },
            { key: 'asset', label: 'Asset', render: function (m) { return DRP.el('div', {}, [DRP.el('a', { class: 'drp-cell-title', href: '/hr/assets/' + m.asset + '/', text: m.asset_name }), DRP.el('span', { class: 'drp-cell-sub font-monospace', text: m.asset_tag })]); } },
            { key: 'kind', label: 'Movement', render: function (m) { return DRP.badge(m.kind_label, { assigned: 'primary', returned: 'success', transferred: 'primary', repair_out: 'warning', repair_back: 'success', lost: 'danger' }[m.kind] || null); } },
            { key: 'from_name', label: 'From', render: function (m) { return m.from_name || '—'; } },
            { key: 'to_name', label: 'To', render: function (m) { return m.to_name || '—'; } },
            { key: 'condition', label: 'Condition', render: function (m) { return m.condition || '—'; } },
            { key: 'notes', label: 'Notes', render: function (m) { return m.notes || '—'; } },
            { key: 'created_by_name', label: 'By' },
        ],
        empty: { title: 'No movements yet', text: 'Every time an asset is added, assigned, returned or repaired it is logged here.' },
    });
}
