// Create or edit a draft stock entry: header fields plus item lines.
let entryDoc = null;
let entryContext = { type: '', id: 0 };

const ADJUSTMENT_REASONS = ['Stock count correction', 'Damaged', 'Expired', 'Lost', 'Found', 'Other']
    .map(function (text) { return { value: text, label: text }; });

const TYPE_TITLES = {
    inward: ['Stock inward', 'Record stock received into a warehouse.'],
    outward: ['Stock outward', 'Record stock issued out of a warehouse.'],
    transfer: ['Warehouse transfer', 'Move stock from one warehouse to another.'],
    adjustment: ['Stock adjustment', 'Correct stock after a count, damage or loss. Use a negative quantity to reduce stock.'],
};

function showOnly(name) {
    document.getElementById('state-loading').classList.toggle('d-none', name !== 'loading');
    document.getElementById('state-error').classList.toggle('d-none', name !== 'error');
    document.getElementById('entry-form').classList.toggle('d-none', name !== 'form');
    document.getElementById('form-actions').classList.toggle('d-none', name !== 'form');
}

async function EntryFormInit(entryType, entryId) {
    entryContext = { type: entryType, id: entryId };
    let entry = null;

    if (entryId) {
        showOnly('loading');
        const [ok, result] = await DRP.request('GET', DRP.ctx.urls.inv_entries + entryId + '/');
        if (!ok) { document.getElementById('error-text').textContent = DRP.errorText(result); showOnly('error'); return; }
        entry = result.data;
        if (entry.status !== 'draft') { window.location.href = '/inventory/entries/' + entryId + '/'; return; }
        entryContext.type = entry.entry_type;
    }

    const warehouses = DRP.can('inventory.warehouse.view')
        ? await DRP.optionsFrom(DRP.ctx.urls.inv_warehouses, { active: 'true' }) : [];
    const type = entryContext.type;

    document.getElementById('form-title').textContent = (entry ? 'Edit ' + entry.number : 'New ' + TYPE_TITLES[type][0].toLowerCase());
    document.getElementById('form-subtitle').textContent = TYPE_TITLES[type][1];
    document.title = TYPE_TITLES[type][0] + ' | ' + document.title.split('|').pop().trim();

    entryDoc = new DRP.DocumentForm({
        header: headerFields(type, warehouses),
        headerValues: entry ? {
            entry_date: entry.entry_date, from_warehouse_id: entry.from_warehouse, to_warehouse_id: entry.to_warehouse,
            reference: entry.reference, reason: entry.reason, remarks: entry.remarks,
        } : { entry_date: new Date().toLocaleDateString('en-CA') },
        lineColumns: lineColumns(type),
        lines: entry ? entry.lines.map(lineValues) : [],
        footer: totalsFooter,
    });
    document.getElementById('entry-form').replaceChildren(entryDoc.node);
    entryDoc.rows.forEach(function (row) { syncBatchFields(row); });
    renderActions();
    showOnly('form');
}

function headerFields(type, warehouses) {
    const fields = [{ name: 'entry_date', label: 'Date', type: 'date', required: true, col: 3 }];
    if (type === 'outward' || type === 'transfer') {
        fields.push({ name: 'from_warehouse_id', label: type === 'transfer' ? 'From warehouse' : 'Issue from warehouse', type: 'select', options: warehouses, required: true, col: 3, placeholder: 'Choose a warehouse' });
    }
    if (type === 'inward' || type === 'transfer' || type === 'adjustment') {
        const label = { inward: 'Receiving warehouse', transfer: 'To warehouse', adjustment: 'Warehouse' }[type];
        fields.push({ name: 'to_warehouse_id', label: label, type: 'select', options: warehouses, required: true, col: 3, placeholder: 'Choose a warehouse' });
    }
    if (type === 'adjustment') fields.push({ name: 'reason', label: 'Reason', type: 'select', options: ADJUSTMENT_REASONS, col: 3, placeholder: 'Choose a reason' });
    else if (type === 'outward') fields.push({ name: 'reason', label: 'Reason', type: 'text', col: 3, maxlength: 100, placeholder: 'For example production issue' });
    fields.push({ name: 'reference', label: 'Reference', type: 'text', col: 3, maxlength: 100, placeholder: 'Document or order number' });
    fields.push({ name: 'remarks', label: 'Remarks', type: 'textarea', col: 12, maxlength: 2000 });
    return fields;
}

function itemLabel(item) { return item.sku + ' · ' + item.name; }

function lineValues(line) {
    const record = { id: line.item, sku: line.item_sku, name: line.item_name, unit: line.unit, track_batches: line.track_batches };
    return {
        item_id: Object.assign({ label: itemLabel(record), record: record }, record),
        quantity: Number(line.quantity), unit_cost: Number(line.unit_cost) || '',
        batch_number: line.batch_number, expiry_date: line.expiry_date, remarks: line.remarks,
    };
}

function lineColumns(type) {
    const stockIn = type === 'inward';
    const columns = [{
        name: 'item_id', label: 'Item', type: 'lookup', required: true, width: '15rem',
        lookup: { url: DRP.ctx.urls.inv_items, labelOf: itemLabel, subOf: function (r) { return (r.category_name ? r.category_name + ' · ' : '') + r.unit; }, params: function () { return { active: 'true' }; } },
        onSelect: function (record, row) {
            row.cells.quantity.input.placeholder = record.unit;
            syncBatchFields(row);
        },
    }];

    if (stockIn) {
        columns.push({ name: 'batch_number', label: 'Batch', type: 'text', maxlength: 50, width: '8rem' });
    } else {
        columns.push({
            name: 'batch_number', label: 'Batch', type: 'lookup', width: '8rem',
            lookup: {
                url: DRP.ctx.urls.inv_batches, allowFree: type === 'adjustment', labelOf: function (r) { return r.batch_number; },
                valueOf: function (r) { return r.batch_number; },
                subOf: function (r) { return DRP.fmt.quantity(r.quantity) + ' available · ' + r.warehouse_name + (r.expiry_date ? ' · expires ' + DRP.fmt.dateOnly(r.expiry_date) : ''); },
                params: function (row, header) {
                    const item = row.data.item_id;
                    return { item: item ? item.id : '', warehouse: header.from_warehouse_id || header.to_warehouse_id || '' };
                },
            },
        });
    }
    if (stockIn || type === 'adjustment') columns.push({ name: 'expiry_date', label: 'Expiry', type: 'date', width: '8.5rem' });
    columns.push({ name: 'quantity', label: 'Quantity', type: 'number', required: true, step: '0.001', min: type === 'adjustment' ? null : '0.001', class: 'drp-num', width: '6rem' });
    columns.push({ name: 'unit_cost', label: type === 'adjustment' ? 'Unit cost (if adding)' : 'Unit cost', type: 'number', step: '0.0001', min: '0', class: 'drp-num', width: '7rem', hidden: !(stockIn || type === 'adjustment') });
    columns.push({ name: 'remarks', label: 'Remarks', type: 'text', maxlength: 255, width: '7rem' });
    return columns;
}

// Batch and expiry only apply to items that track batches.
function syncBatchFields(row) {
    const item = row.data.item_id;
    const tracked = Boolean(item && item.track_batches);
    row.enable('batch_number', tracked);
    if (row.cells.expiry_date) row.enable('expiry_date', tracked);
    row.cells.batch_number.column.required = tracked;
}

function totalsFooter(rows) {
    let quantity = 0;
    let value = 0;
    rows.forEach(function (row) {
        const q = row.get('quantity') || 0;
        quantity += q;
        if (row.cells.unit_cost) value += q * (row.get('unit_cost') || 0);
    });
    const parts = [DRP.el('div', { class: 'text-muted small', text: 'Total quantity' }), DRP.el('div', { class: 'fw-semibold drp-num', text: DRP.fmt.quantity(quantity) })];
    if (entryContext.type === 'inward' && value > 0) {
        parts.push(DRP.el('div', { class: 'text-muted small mt-2', text: 'Total cost' }), DRP.el('div', { class: 'fw-semibold drp-num', text: DRP.fmt.money(value) }));
    }
    return DRP.el('div', {}, parts);
}

function renderActions() {
    const box = document.getElementById('form-actions');
    const buttons = [
        DRP.el('a', { class: 'btn btn-outline-secondary', href: entryContext.id ? '/inventory/entries/' + entryContext.id + '/' : '/inventory/entries/', text: 'Cancel' }),
        DRP.el('button', { type: 'button', class: 'btn btn-outline-secondary', id: 'btn-save', onClick: function () { saveEntry(false); } }, 'Save draft'),
    ];
    if (DRP.can('inventory.entry.post')) {
        buttons.push(DRP.el('button', { type: 'button', class: 'btn btn-primary', id: 'btn-post', onClick: function () { saveEntry(true); } }, [DRP.icon('check'), ' Save and post']));
    }
    box.replaceChildren(...buttons);
}

function setSaving(saving) {
    ['btn-save', 'btn-post'].forEach(function (id) {
        const btn = document.getElementById(id);
        if (btn) btn.disabled = saving;
    });
}

function buildPayload(data) {
    const header = data.header;
    const payload = {
        entry_date: header.entry_date, reference: header.reference || '', remarks: header.remarks || '',
        reason: header.reason || '',
        lines: data.lines.map(function (line) {
            const out = { item_id: line.item_id, quantity: line.quantity };
            if (line.unit_cost !== null && line.unit_cost !== undefined && line.unit_cost !== '') out.unit_cost = line.unit_cost;
            if (line.batch_number) out.batch_number = line.batch_number;
            if (line.expiry_date) out.expiry_date = line.expiry_date;
            if (line.remarks) out.remarks = line.remarks;
            return out;
        }),
    };
    if ('from_warehouse_id' in header) payload.from_warehouse_id = header.from_warehouse_id;
    if ('to_warehouse_id' in header) payload.to_warehouse_id = header.to_warehouse_id;
    if (!entryContext.id) payload.entry_type = entryContext.type;
    return payload;
}

async function saveEntry(andPost) {
    const data = entryDoc.collect();
    if (!data) return;

    setSaving(true);
    const payload = buildPayload(data);
    const [ok, result] = entryContext.id
        ? await DRP.request('PUT', DRP.ctx.urls.inv_entries + entryContext.id + '/', payload)
        : await DRP.request('POST', DRP.ctx.urls.inv_entries, payload);

    if (!ok) { setSaving(false); entryDoc.showError(DRP.errorText(result)); return; }
    const saved = result.data;

    if (andPost) {
        const [posted, postResult] = await DRP.request('POST', DRP.ctx.urls.inv_entries + saved.id + '/post/');
        if (!posted) {
            // The draft is saved; the user finishes it from its page.
            window.location.href = '/inventory/entries/' + saved.id + '/?post_failed=' + encodeURIComponent(DRP.errorText(postResult));
            return;
        }
    }
    window.location.href = '/inventory/entries/' + saved.id + '/' + (andPost ? '?posted=1' : '?saved=1');
}
