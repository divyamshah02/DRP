let accountsTable = null;

const ACCOUNT_TYPES = [{ value: 'asset', label: 'Asset' }, { value: 'liability', label: 'Liability' }, { value: 'equity', label: 'Equity' },
                       { value: 'income', label: 'Income' }, { value: 'expense', label: 'Expense' }];

function AccountsListInit() {
    const canManage = DRP.can('finance.account.manage');
    const addBtn = canManage
        ? DRP.el('button', { type: 'button', class: 'btn btn-primary', onClick: function () { openAccountForm(null); } }, [DRP.icon('plus'), ' Add account'])
        : null;
    accountsTable = new DRP.DataTable({
        el: '#accounts-table',
        url: DRP.ctx.urls.fin_accounts,
        searchPlaceholder: 'Search code or name',
        defaultOrdering: 'code',
        toolbarActions: addBtn ? [addBtn] : [],
        filters: [
            { key: 'type', label: 'All types', options: ACCOUNT_TYPES },
            { key: 'active', label: 'All statuses', options: [{ value: 'true', label: 'Active' }, { value: 'false', label: 'Inactive' }] },
        ],
        columns: [
            { key: 'code', label: 'Code', sort: 'code', class: 'font-monospace text-nowrap', render: function (row) { return row.code; } },
            { key: 'name', label: 'Account', sort: 'name', render: function (row) {
                return DRP.el('div', {}, [DRP.el('span', { class: 'drp-cell-title', text: row.name }), row.description ? DRP.el('span', { class: 'drp-cell-sub', text: row.description }) : null]);
            } },
            { key: 'type', label: 'Type', render: function (row) { return row.type_label; } },
            { key: 'balance', label: 'Balance', class: 'drp-num', render: function (row) {
                if (row.balance === null || row.balance === undefined) return '—';
                return DRP.can('finance.report.view') ? DRP.el('a', { href: '/finance/reports/ledger/?account=' + row.id, text: DRP.fmt.money(row.balance) }) : DRP.fmt.money(row.balance);
            } },
            { key: 'active', label: 'Status', render: function (row) { return row.is_system ? DRP.el('span', { class: 'd-inline-flex gap-1' }, [DRP.activeBadge(row), DRP.badge('Standard')]) : DRP.activeBadge(row); } },
        ],
        actions: function (row) {
            return [
                { label: 'Edit account', icon: 'edit', hidden: !canManage, onClick: openAccountForm },
                { label: 'Deactivate account', icon: 'ban', danger: true, hidden: !canManage || !row.active || row.is_system, onClick: deactivateAccount },
                { label: 'Reactivate account', icon: 'rotate-ccw', hidden: !canManage || row.active, onClick: reactivateAccount },
            ];
        },
        empty: { title: 'No accounts yet', text: 'The standard accounts are created when Finance is switched on.' },
    });
}

function openAccountForm(row) {
    const editing = row !== null;
    DRP.openForm({
        title: editing ? 'Edit account' : 'Add account', submitText: editing ? 'Save changes' : 'Create account', size: 'md',
        values: row ? { code: row.code, name: row.name, account_type: row.account_type, description: row.description } : { account_type: 'expense' },
        fields: [
            { name: 'code', label: 'Code', type: 'text', required: true, maxlength: 20, col: 4, help: row && row.is_system ? 'Standard accounts keep their code.' : 'For example 6500.' },
            { name: 'name', label: 'Name', type: 'text', required: true, maxlength: 150, col: 8 },
            { name: 'account_type', label: 'Type', type: 'select', options: ACCOUNT_TYPES, required: true, col: 12,
              help: 'Assets and expenses grow with debits; liabilities, equity and income grow with credits.' },
            { name: 'description', label: 'Description', type: 'text', maxlength: 255, col: 12 },
        ],
        onSubmit: function (body) {
            return editing ? DRP.request('PUT', DRP.ctx.urls.fin_accounts + row.id + '/', body) : DRP.request('POST', DRP.ctx.urls.fin_accounts, body);
        },
        onSuccess: function () { DRP.toast(editing ? 'Account updated.' : 'Account created.'); accountsTable.reload(); },
    });
}

async function deactivateAccount(row) {
    const confirmed = await DRP.confirm({ title: 'Deactivate ' + row.name + '?', message: 'It can no longer be picked on new entries. Its history stays.', confirmText: 'Deactivate', danger: true });
    if (!confirmed) return;
    const [ok, result] = await DRP.request('DELETE', DRP.ctx.urls.fin_accounts + row.id + '/');
    if (ok) { DRP.toast('Account deactivated.'); accountsTable.reload(); } else { DRP.toast(DRP.errorText(result), 'danger'); }
}

async function reactivateAccount(row) {
    const [ok, result] = await DRP.request('PUT', DRP.ctx.urls.fin_accounts + row.id + '/', { active: true });
    if (ok) { DRP.toast('Account reactivated.'); accountsTable.reload(); } else { DRP.toast(DRP.errorText(result), 'danger'); }
}
