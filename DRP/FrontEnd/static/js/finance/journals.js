const JV_API = () => DRP.ctx.urls.fin_journals;

// Where an automatic entry came from, and the page to open.
const JOURNAL_SOURCES = {
    'sales.invoice': ['Sales invoice', '/sales/invoices/'], 'sales.payment': ['Customer payment', null], 'sales.creditnote': ['Credit note', '/sales/credit-notes/'],
    'sales.delivery': ['Delivery', '/sales/deliveries/'], 'sales.return': ['Sales return', '/sales/returns/'],
    'procurement.receipt': ['Goods receipt', '/procurement/receipts/'], 'procurement.return': ['Purchase return', '/procurement/returns/'],
    'finance.bill': ['Bill', '/finance/bills/'], 'finance.billpayment': ['Bill payment', null],
    'hr.payroll': ['Payroll', '/hr/payroll/'], 'hr.payrollpay': ['Payroll payment', '/hr/payroll/'],
    'production.issue': ['Materials issued to production', null], 'production.output': ['Finished goods from production', null],
};

function journalSourceLabel(entry) {
    const source = JOURNAL_SOURCES[entry.source_type];
    return source ? source[0] : (entry.source_type ? entry.source_type : 'Manual entry');
}

function JournalsListInit() {
    const canManage = DRP.can('finance.journal.manage');
    new DRP.DataTable({
        el: '#journals-table',
        url: JV_API(),
        searchPlaceholder: 'Search number or memo',
        defaultOrdering: '-date',
        toolbarActions: canManage ? [DRP.el('a', { class: 'btn btn-primary', href: '/finance/journal-form/' }, [DRP.icon('plus'), ' New journal entry'])] : [],
        filters: [
            { key: 'kind', label: 'All entries', options: [{ value: 'manual', label: 'Manual' }, { value: 'automatic', label: 'From other modules' }] },
            { key: 'status', label: 'All statuses', options: [{ value: 'draft', label: 'Draft' }, { value: 'posted', label: 'Posted' }, { value: 'reversed', label: 'Reversed' }, { value: 'cancelled', label: 'Cancelled' }] },
            { key: 'date_from', label: 'From', type: 'date' },
            { key: 'date_to', label: 'To', type: 'date' },
        ],
        columns: [
            { key: 'number', label: 'Number', sort: 'number', class: 'text-nowrap', render: function (row) { return DRP.docLink(row.number, '/finance/journals/' + row.id + '/'); } },
            { key: 'journal_date', label: 'Date', sort: 'date', class: 'text-nowrap', render: function (row) { return DRP.fmt.dateOnly(row.journal_date); } },
            { key: 'memo', label: 'Memo', render: function (row) { return row.memo || '—'; } },
            { key: 'source', label: 'From', render: function (row) { return journalSourceLabel(row); } },
            { key: 'total', label: 'Amount', class: 'drp-num', render: function (row) { return DRP.fmt.money(row.total); } },
            { key: 'status', label: 'Status', render: function (row) { return DRP.statusBadge(row.status, row.status_label, { posted: 'success', reversed: 'warning' }); } },
        ],
        empty: { title: 'No journal entries yet', text: 'Entries appear here as documents are posted, or when you add one by hand.',
                 actionLabel: canManage ? 'New journal entry' : null, onAction: function () { window.location.href = '/finance/journal-form/'; } },
    });
}

function JournalDetailInit(id) {
    const post = function (action) { return function () { return DRP.request('POST', JV_API() + id + '/' + action + '/', {}); }; };
    new DRP.DocumentDetail({
        api: JV_API(), id: id, backUrl: '/finance/journals/', backLabel: 'Journal entries',
        eyebrow: function (doc) { return journalSourceLabel(doc); },
        title: function (doc) { return doc.number; },
        status: function (doc) { return DRP.statusBadge(doc.status, doc.status_label, { posted: 'success', reversed: 'warning' }); },
        facts: function (doc) {
            const source = JOURNAL_SOURCES[doc.source_type];
            return [
                ['Date', DRP.fmt.dateOnly(doc.journal_date)], ['Memo', doc.memo], ['Entered by', doc.created_by_name],
                doc.source_type ? ['Created by', source && source[1] && doc.source_id ? DRP.el('a', { href: source[1] + doc.source_id + '/', text: source[0] + ' #' + doc.source_id }) : journalSourceLabel(doc)] : null,
                doc.reversal_of ? ['Reverses', doc.reversal_of_number] : null,
                doc.reversed_by ? ['Reversed by', doc.reversed_by.number] : null,
                doc.posted_at ? ['Posted', DRP.fmt.datetime(doc.posted_at) + (doc.posted_by_name ? ' by ' + doc.posted_by_name : '')] : null,
            ].map(function (pair) { return pair && pair[1] instanceof Node ? [pair[0], pair[1].textContent] : pair; });
        },
        lineColumns: [
            { label: 'Account', render: function (l) {
                return DRP.can('finance.report.view')
                    ? DRP.el('a', { href: '/finance/reports/ledger/?account=' + l.account, text: l.account_code + ' · ' + l.account_name })
                    : l.account_code + ' · ' + l.account_name;
            } },
            { label: 'Memo', render: function (l) { return l.memo; } },
            { label: 'Debit', class: 'drp-num', render: function (l) { return Number(l.debit) ? DRP.fmt.money(l.debit) : ''; } },
            { label: 'Credit', class: 'drp-num', render: function (l) { return Number(l.credit) ? DRP.fmt.money(l.credit) : ''; } },
        ],
        totals: function (doc) { return [['Total debits', DRP.fmt.money(doc.total)], ['Total credits', DRP.fmt.money(doc.total)]]; },
        notes: function (doc) { return doc.notes; },
        actions: function (doc) {
            const canPost = DRP.can('finance.journal.post');
            return [
                { label: 'Edit', icon: 'edit', href: '/finance/journal-form/?id=' + doc.id, show: doc.status === 'draft' && DRP.can('finance.journal.manage') },
                { label: 'Post entry', icon: 'check', kind: 'primary', show: doc.status === 'draft' && canPost, run: post('post'), success: 'Entry posted.',
                  confirm: { title: 'Post ' + doc.number + '?', message: 'It is added to the books and can no longer be edited.', confirmText: 'Post entry' } },
                { label: 'Discard draft', icon: 'x', kind: 'danger', show: doc.status === 'draft' && canPost, run: post('cancel'), success: 'Draft discarded.',
                  confirm: { title: 'Discard ' + doc.number + '?', message: 'The draft is removed.', danger: true } },
                { label: 'Reverse entry', icon: 'rotate-ccw', kind: 'danger', show: doc.status === 'posted' && !doc.is_automatic && !doc.reversal_of && canPost, run: post('cancel'), success: 'Entry reversed.',
                  confirm: { title: 'Reverse ' + doc.number + '?', message: 'A new entry with debits and credits swapped is posted today. The original stays as it is.', confirmText: 'Reverse entry', danger: true } },
            ];
        },
    });
}

function journalTotals(rows) {
    let debit = 0;
    let credit = 0;
    rows.forEach(function (row) { debit += row.get('debit') || 0; credit += row.get('credit') || 0; });
    return { debit: debit, credit: credit, difference: Math.round((debit - credit) * 100) / 100 };
}

function JournalFormInit(id) {
    new DRP.DocumentFormPage({
        api: JV_API(), id: id, backUrl: '/finance/journals/',
        detailUrl: function (doc) { return '/finance/journals/' + doc.id + '/'; },
        editable: function (doc) { return doc.status === 'draft'; },
        heading: function (doc) { return doc ? 'Edit ' + doc.number : 'New journal entry'; },
        subtitle: 'Debits must equal credits. Use it for opening balances, adjustments and anything the other modules do not post.',
        prepare: async function () {
            const accounts = await DRP.fetchOptions(DRP.ctx.urls.fin_accounts, { active: 'true' });
            return { accounts: accounts.map(function (a) { return { value: a.id, label: a.code + ' · ' + a.name }; }) };
        },
        header: function () {
            return [
                { name: 'journal_date', label: 'Date', type: 'date', required: true, col: 3 },
                { name: 'memo', label: 'Memo', type: 'text', maxlength: 255, col: 9, placeholder: 'What this entry is for' },
            ];
        },
        headerValues: function (doc) { return doc ? { journal_date: doc.journal_date, memo: doc.memo } : { journal_date: new Date().toLocaleDateString('en-CA') }; },
        lineColumns: function (context) {
            return [
                { name: 'account_id', label: 'Account', type: 'select', options: context.accounts, required: true, width: '18rem', placeholder: 'Choose an account' },
                { name: 'debit', label: 'Debit', type: 'number', step: '0.01', min: '0', class: 'drp-num', width: '9rem' },
                { name: 'credit', label: 'Credit', type: 'number', step: '0.01', min: '0', class: 'drp-num', width: '9rem' },
                { name: 'memo', label: 'Memo', type: 'text', maxlength: 255, width: '14rem' },
            ];
        },
        lines: function (doc) {
            if (!doc) return [{}, {}];
            return doc.lines.map(function (l) { return { account_id: l.account, debit: Number(l.debit) || null, credit: Number(l.credit) || null, memo: l.memo }; });
        },
        footer: function (rows) {
            const t = journalTotals(rows);
            const line = function (label, value, strong, danger) {
                return DRP.el('div', { class: 'd-flex justify-content-between gap-4' + (strong ? ' fw-semibold border-top pt-2 mt-1' : '') + (danger ? ' text-danger' : '') }, [
                    DRP.el('span', { class: strong || danger ? '' : 'text-muted', text: label }), DRP.el('span', { class: 'drp-num', text: DRP.fmt.money(value) })]);
            };
            return DRP.el('div', { style: 'min-width:16rem' }, [line('Debits', t.debit), line('Credits', t.credit), line(t.difference ? 'Out of balance by' : 'Balanced', Math.abs(t.difference), true, Boolean(t.difference))]);
        },
        toPayload: function (header, lines) {
            return { journal_date: header.journal_date, memo: header.memo, lines: lines.map(function (l) {
                const out = { account_id: l.account_id };
                if (l.debit) out.debit = l.debit;
                if (l.credit) out.credit = l.credit;
                if (l.memo) out.memo = l.memo;
                return out;
            }) };
        },
        buttons: [{ label: 'Save and post', icon: 'check', primary: true, show: function () { return DRP.can('finance.journal.post'); },
                    then: function (saved) { return DRP.request('POST', JV_API() + saved.id + '/post/', {}); }, notice: 'Entry posted.' }],
    });
}
