let detailId = 0;
let detailEntry = null;

const DETAIL_STATUS = { draft: [null, 'Draft'], posted: ['success', 'Posted'], cancelled: ['danger', 'Cancelled'] };

function EntryDetailInit(entryId) {
    detailId = entryId;
    document.getElementById('btn-retry').addEventListener('click', loadEntry);
    showNoticeFromUrl();
    loadEntry();
}

function showNoticeFromUrl() {
    const params = new URLSearchParams(window.location.search);
    const box = document.getElementById('detail-notice');
    let text = '';
    let kind = 'alert-success';
    if (params.get('posted')) text = 'Entry posted. Stock has been updated.';
    else if (params.get('saved')) text = 'Draft saved.';
    else if (params.get('post_failed')) { text = 'The draft was saved but could not be posted: ' + params.get('post_failed'); kind = 'alert-warning'; }
    if (text) { box.textContent = text; box.classList.add(kind); box.classList.remove('d-none'); }
}

function showState(name) {
    ['loading', 'error', 'content'].forEach(function (state) {
        document.getElementById('state-' + state).classList.toggle('d-none', state !== name);
    });
}

async function loadEntry() {
    showState('loading');
    const [ok, result] = await DRP.request('GET', DRP.ctx.urls.inv_entries + detailId + '/');
    if (!ok) { document.getElementById('error-text').textContent = DRP.errorText(result); showState('error'); return; }
    detailEntry = result.data;
    render(detailEntry);
    showState('content');
}

function fact(label, value) {
    return DRP.el('div', {}, [DRP.el('dt', { text: label }), DRP.el('dd', { text: value || '—' })]);
}

function render(entry) {
    const status = DETAIL_STATUS[entry.status] || [null, entry.status];
    document.getElementById('entry-type').textContent = entry.entry_type_label;
    document.getElementById('entry-number').textContent = entry.number;
    document.getElementById('entry-status').replaceChildren(DRP.badge(status[1], status[0]));
    document.title = entry.number + ' | ' + document.title.split('|').pop().trim();

    const warehouse = entry.from_warehouse_name && entry.to_warehouse_name
        ? entry.from_warehouse_name + ' → ' + entry.to_warehouse_name
        : (entry.from_warehouse_name || entry.to_warehouse_name);
    const facts = [
        fact('Date', DRP.fmt.dateOnly(entry.entry_date)),
        fact('Warehouse', warehouse),
        fact('Reference', entry.reference),
        fact('Reason', entry.reason),
        fact('Created by', entry.created_by_name),
    ];
    if (entry.posted_at) facts.push(fact('Posted', DRP.fmt.datetime(entry.posted_at) + (entry.posted_by_name ? ' by ' + entry.posted_by_name : '')));
    if (entry.cancelled_at) facts.push(fact('Cancelled', DRP.fmt.datetime(entry.cancelled_at)));
    if (entry.source_type) facts.push(fact('Created from', entry.source_type));
    document.getElementById('entry-facts').replaceChildren(...facts);

    renderLines(entry);
    document.getElementById('entry-remarks').textContent = entry.remarks ? 'Remarks: ' + entry.remarks : '';
    renderActions(entry);
}

function renderLines(entry) {
    const showCost = entry.entry_type === 'inward' || entry.entry_type === 'adjustment';
    const showBatch = entry.lines.some(function (l) { return l.batch_number; });
    const heads = ['Item'];
    if (showBatch) heads.push('Batch');
    heads.push('Quantity');
    if (showCost) heads.push('Unit cost', 'Value');
    if (entry.lines.some(function (l) { return l.remarks; })) heads.push('Remarks');

    document.getElementById('lines-head').replaceChildren(...heads.map(function (text) {
        return DRP.el('th', { scope: 'col', class: ['Quantity', 'Unit cost', 'Value'].includes(text) ? 'drp-num' : null, text: text });
    }));

    document.getElementById('lines-body').replaceChildren(...entry.lines.map(function (line) {
        const cells = [DRP.el('td', {}, DRP.el('div', {}, [
            DRP.el('span', { class: 'drp-cell-title', text: line.item_name }),
            DRP.el('span', { class: 'drp-cell-sub font-monospace', text: line.item_sku }),
        ]))];
        if (showBatch) {
            cells.push(DRP.el('td', { text: line.batch_number ? line.batch_number + (line.expiry_date ? ' (expires ' + DRP.fmt.dateOnly(line.expiry_date) + ')' : '') : '—' }));
        }
        cells.push(DRP.el('td', { class: 'drp-num', text: DRP.fmt.quantity(line.quantity) + ' ' + line.unit }));
        if (showCost) {
            cells.push(DRP.el('td', { class: 'drp-num', text: Number(line.unit_cost) ? DRP.fmt.cost(line.unit_cost) : '—' }));
            cells.push(DRP.el('td', { class: 'drp-num', text: Number(line.unit_cost) ? DRP.fmt.money(Number(line.unit_cost) * Number(line.quantity)) : '—' }));
        }
        if (heads.includes('Remarks')) cells.push(DRP.el('td', { text: line.remarks || '—' }));
        return DRP.el('tr', {}, cells);
    }));
}

function renderActions(entry) {
    const actions = [];
    if (entry.status === 'draft' && DRP.can('inventory.entry.manage')) {
        actions.push(DRP.el('a', { class: 'btn btn-outline-secondary', href: '/inventory/entry-form/?id=' + entry.id }, [DRP.icon('edit'), ' Edit']));
    }
    if (entry.status === 'draft' && DRP.can('inventory.entry.post')) {
        actions.push(DRP.el('button', { type: 'button', class: 'btn btn-primary', onClick: postEntry }, [DRP.icon('check'), ' Post']));
    }
    if (entry.status !== 'cancelled' && DRP.can('inventory.entry.cancel')) {
        actions.push(DRP.el('button', { type: 'button', class: 'btn btn-outline-secondary', onClick: cancelEntry }, [DRP.icon('ban'), entry.status === 'draft' ? ' Discard draft' : ' Cancel entry']));
    }
    document.getElementById('entry-actions').replaceChildren(...actions);
}

async function postEntry() {
    const confirmed = await DRP.confirm({
        title: 'Post ' + detailEntry.number + '?',
        message: 'Stock changes straight away. You can still cancel the entry later, which reverses it.',
        confirmText: 'Post entry',
    });
    if (!confirmed) return;
    const [ok, result] = await DRP.request('POST', DRP.ctx.urls.inv_entries + detailId + '/post/');
    if (ok) { DRP.toast('Entry posted. Stock has been updated.'); loadEntry(); } else { DRP.toast(DRP.errorText(result), 'danger'); }
}

async function cancelEntry() {
    const posted = detailEntry.status === 'posted';
    const confirmed = await DRP.confirm({
        title: (posted ? 'Cancel ' : 'Discard ') + detailEntry.number + '?',
        message: posted ? 'Stock is reversed with opposite movements. This only works if the stock has not been used since.'
            : 'The draft is cancelled. Stock does not change.',
        confirmText: posted ? 'Cancel entry' : 'Discard draft', danger: true,
    });
    if (!confirmed) return;
    const [ok, result] = await DRP.request('POST', DRP.ctx.urls.inv_entries + detailId + '/cancel/');
    if (ok) { DRP.toast(posted ? 'Entry cancelled and stock reversed.' : 'Draft discarded.'); loadEntry(); } else { DRP.toast(DRP.errorText(result), 'danger'); }
}
