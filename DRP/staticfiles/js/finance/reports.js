// Financial statements: a filter bar and plain tables, rebuilt whenever the filters change.
const todayISO = function () { return new Date().toLocaleDateString('en-CA'); };
const yearStartISO = function () { return new Date().getFullYear() + '-01-01'; };

function reportField(label, input) {
    return DRP.el('label', { class: 'd-flex flex-column gap-1' }, [DRP.el('span', { class: 'small fw-semibold', text: label }), input]);
}

function dateInput(id, value) {
    return DRP.el('input', { type: 'date', class: 'form-control', id: id, value: value });
}

function reportShell(fields, load) {
    const bar = document.getElementById('report-filter-fields');
    bar.replaceChildren(...fields, DRP.el('button', { type: 'submit', class: 'btn btn-primary' }, 'Show report'),
        DRP.el('button', { type: 'button', class: 'btn btn-outline-secondary', onClick: function () { window.print(); } }, [DRP.icon('printer'), ' Print']));
    const run = async function () {
        const root = document.getElementById('report-root');
        const error = document.getElementById('report-error');
        error.classList.add('d-none');
        root.replaceChildren(DRP.el('span', { class: 'drp-skeleton', style: 'height:12rem' }));
        const [ok, result] = await load();
        if (!ok) { error.textContent = DRP.errorText(result); error.classList.remove('d-none'); root.replaceChildren(); return; }
        root.replaceChildren(result);
    };
    document.getElementById('report-filters').addEventListener('submit', function (event) { event.preventDefault(); run(); });
    run();
}

function amountCell(value, bold) {
    return DRP.el('td', { class: 'drp-num' + (bold ? ' fw-semibold' : ''), text: Number(value) ? DRP.fmt.money(value) : '' });
}

function reportTable(head, body, foot) {
    return DRP.el('div', { class: 'card' }, DRP.el('div', { class: 'drp-table-wrap' }, DRP.el('table', { class: 'table align-middle mb-0' }, [
        DRP.el('thead', {}, DRP.el('tr', {}, head.map(function (h) { return DRP.el('th', { scope: 'col', class: h[1], text: h[0] }); }))),
        DRP.el('tbody', {}, body), foot ? DRP.el('tfoot', {}, foot) : null])));
}

function ledgerLink(row, label) {
    return DRP.el('a', { href: '/finance/reports/ledger/?account=' + row.id + '&date_to=' + todayISO(), text: label });
}

// ---- Trial balance --------------------------------------------------------------
function TrialBalanceInit() {
    const asOf = dateInput('as-of', todayISO());
    reportShell([reportField('As of', asOf)], async function () {
        const [ok, result] = await DRP.request('GET', DRP.url(DRP.ctx.urls.fin_report_trial, { as_of: asOf.value }));
        if (!ok) return [false, result];
        const data = result.data;
        const rows = data.rows.map(function (row) {
            return DRP.el('tr', {}, [DRP.el('td', { class: 'font-monospace', text: row.code }), DRP.el('td', {}, ledgerLink(row, row.name)), amountCell(row.debit), amountCell(row.credit)]);
        });
        const foot = DRP.el('tr', { class: 'fw-semibold' }, [DRP.el('td', { colspan: '2', text: 'Total' }), amountCell(data.total_debit, true), amountCell(data.total_credit, true)]);
        return [true, data.rows.length ? reportTable([['Code', ''], ['Account', ''], ['Debit', 'drp-num'], ['Credit', 'drp-num']], rows, foot)
            : DRP.el('div', { class: 'card' }, DRP.el('div', { class: 'drp-state' }, DRP.el('p', { class: 'text-muted mb-0', text: 'Nothing has been posted to the books yet.' })))];
    });
}

// ---- Profit and loss ----------------------------------------------------------------
function statementRows(rows) {
    return rows.map(function (row) {
        return DRP.el('tr', {}, [DRP.el('td', { class: 'font-monospace', text: row.code }), DRP.el('td', {}, row.id ? ledgerLink(row, row.name) : row.name), amountCell(row.amount)]);
    });
}

function subtotalRow(label, value, strong) {
    return DRP.el('tr', { class: strong ? 'fw-semibold' : 'text-muted' }, [DRP.el('td', { colspan: '2', text: label }), amountCell(value, strong)]);
}

function IncomeStatementInit() {
    const from = dateInput('date-from', yearStartISO());
    const to = dateInput('date-to', todayISO());
    reportShell([reportField('From', from), reportField('To', to)], async function () {
        const [ok, result] = await DRP.request('GET', DRP.url(DRP.ctx.urls.fin_report_income, { date_from: from.value, date_to: to.value }));
        if (!ok) return [false, result];
        const d = result.data;
        const body = [DRP.el('tr', { class: 'table-light' }, DRP.el('th', { colspan: '3', text: 'Income' })), ...statementRows(d.income), subtotalRow('Total income', d.total_income),
                      DRP.el('tr', { class: 'table-light' }, DRP.el('th', { colspan: '3', text: 'Expenses' })), ...statementRows(d.expenses), subtotalRow('Total expenses', d.total_expenses)];
        const foot = DRP.el('tr', { class: 'fw-semibold' }, [DRP.el('td', { colspan: '2', text: d.net_profit >= 0 ? 'Net profit' : 'Net loss' }), amountCell(d.net_profit, true)]);
        return [true, reportTable([['Code', ''], ['Account', ''], ['Amount', 'drp-num']], body, foot)];
    });
}

// ---- Balance sheet ---------------------------------------------------------------------
function BalanceSheetInit() {
    const asOf = dateInput('as-of', todayISO());
    reportShell([reportField('As of', asOf)], async function () {
        const [ok, result] = await DRP.request('GET', DRP.url(DRP.ctx.urls.fin_report_balance, { as_of: asOf.value }));
        if (!ok) return [false, result];
        const d = result.data;
        const section = function (title, rows, total, label) {
            return [DRP.el('tr', { class: 'table-light' }, DRP.el('th', { colspan: '3', text: title })), ...statementRows(rows), subtotalRow(label, total, true)];
        };
        const body = [...section('Assets', d.assets, d.total_assets, 'Total assets'), ...section('Liabilities', d.liabilities, d.total_liabilities, 'Total liabilities'),
                      ...section('Equity', d.equity, d.total_equity, 'Total equity')];
        const foot = DRP.el('tr', { class: 'fw-semibold' }, [DRP.el('td', { colspan: '2', text: 'Liabilities and equity' }), amountCell(Number(d.total_liabilities) + Number(d.total_equity), true)]);
        const note = d.balanced ? null : DRP.el('div', { class: 'alert alert-warning', role: 'alert', text: 'Assets and liabilities plus equity differ. Check for unposted or unbalanced entries.' });
        return [true, DRP.el('div', {}, [note, reportTable([['Code', ''], ['Account', ''], ['Amount', 'drp-num']], body, foot)])];
    });
}

// ---- General ledger -----------------------------------------------------------------------
async function LedgerInit() {
    const params = new URLSearchParams(window.location.search);
    const accounts = await DRP.fetchOptions(DRP.ctx.urls.fin_accounts, {});
    const select = DRP.el('select', { class: 'form-select', id: 'ledger-account', style: 'min-width:18rem' },
        [DRP.el('option', { value: '', text: 'Choose an account' })].concat(accounts.map(function (a) { return DRP.el('option', { value: a.id, text: a.code + ' · ' + a.name }); })));
    select.value = params.get('account') || '';
    const from = dateInput('date-from', params.get('date_from') || yearStartISO());
    const to = dateInput('date-to', params.get('date_to') || todayISO());
    reportShell([reportField('Account', select), reportField('From', from), reportField('To', to)], async function () {
        if (!select.value) return [true, DRP.el('div', { class: 'card' }, DRP.el('div', { class: 'drp-state' }, DRP.el('p', { class: 'text-muted mb-0', text: 'Choose an account to see its ledger.' })))];
        const [ok, result] = await DRP.request('GET', DRP.url(DRP.ctx.urls.fin_report_ledger, { account: select.value, date_from: from.value, date_to: to.value }));
        if (!ok) return [false, result];
        const d = result.data;
        const rows = [DRP.el('tr', { class: 'text-muted' }, [DRP.el('td', { colspan: '4', text: 'Opening balance' }), DRP.el('td'), DRP.el('td', { class: 'drp-num', text: DRP.fmt.money(d.opening) })])].concat(d.rows.map(function (row) {
            return DRP.el('tr', {}, [DRP.el('td', { class: 'text-nowrap', text: DRP.fmt.dateOnly(row.date) }),
                DRP.el('td', {}, DRP.can('finance.journal.view') ? DRP.docLink(row.number, '/finance/journals/' + row.journal + '/') : row.number),
                DRP.el('td', { text: row.memo }), amountCell(row.debit), amountCell(row.credit), DRP.el('td', { class: 'drp-num', text: DRP.fmt.money(row.balance) })]);
        }));
        const foot = DRP.el('tr', { class: 'fw-semibold' }, [DRP.el('td', { colspan: '5', text: 'Closing balance' }), DRP.el('td', { class: 'drp-num', text: DRP.fmt.money(d.closing) })]);
        return [true, reportTable([['Date', ''], ['Entry', ''], ['Memo', ''], ['Debit', 'drp-num'], ['Credit', 'drp-num'], ['Balance', 'drp-num']], rows, foot)];
    });
}
