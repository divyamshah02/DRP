let taxTable = null;

function TaxRatesInit() {
    const canManage = DRP.can('core.tax.manage');
    const addBtn = canManage
        ? DRP.el('button', { type: 'button', class: 'btn btn-primary', onClick: function () { openTaxForm(null); } }, [DRP.icon('plus'), ' Add tax rate'])
        : null;

    taxTable = new DRP.DataTable({
        el: '#tax-table',
        url: DRP.ctx.urls.tax_rates,
        searchPlaceholder: 'Search tax rates',
        defaultOrdering: 'name',
        toolbarActions: addBtn ? [addBtn] : [],
        filters: [{ key: 'active', label: 'All statuses', options: [{ value: 'true', label: 'Active' }, { value: 'false', label: 'Inactive' }] }],
        columns: [
            { key: 'name', label: 'Name', sort: 'name', render: function (row) { return DRP.el('span', { class: 'drp-cell-title', text: row.name }); } },
            { key: 'rate', label: 'Rate', sort: 'rate', class: 'drp-num', render: function (row) { return Number(row.rate) + '%'; } },
            { key: 'active', label: 'Status', render: DRP.activeBadge },
        ],
        actions: function (row) {
            return [
                { label: 'Edit tax rate', icon: 'edit', hidden: !canManage, onClick: openTaxForm },
                { label: 'Deactivate tax rate', icon: 'ban', danger: true, hidden: !canManage || !row.active, onClick: deactivateTax },
                { label: 'Reactivate tax rate', icon: 'rotate-ccw', hidden: !canManage || row.active, onClick: reactivateTax },
            ];
        },
        empty: { title: 'No tax rates yet', text: 'Add the rates you charge or pay, for example VAT 20%.', actionLabel: canManage ? 'Add tax rate' : null, onAction: function () { openTaxForm(null); } },
    });
}

function openTaxForm(row) {
    const editing = row !== null;
    DRP.openForm({
        title: editing ? 'Edit tax rate' : 'Add tax rate',
        submitText: editing ? 'Save changes' : 'Create tax rate',
        size: 'md',
        values: row ? { name: row.name, rate: Number(row.rate) } : {},
        fields: [
            { name: 'name', label: 'Name', type: 'text', required: true, maxlength: 100, col: 12, placeholder: 'For example VAT 20%' },
            { name: 'rate', label: 'Rate (%)', type: 'number', required: true, step: '0.01', min: '0', col: 12,
              help: 'Documents keep the rate they were created with, so changing it here does not alter past documents.' },
        ],
        onSubmit: function (body) {
            return editing
                ? DRP.request('PUT', DRP.ctx.urls.tax_rates + row.id + '/', body)
                : DRP.request('POST', DRP.ctx.urls.tax_rates, body);
        },
        onSuccess: function () { DRP.toast(editing ? 'Tax rate updated.' : 'Tax rate created.'); taxTable.reload(); },
    });
}

async function deactivateTax(row) {
    const confirmed = await DRP.confirm({
        title: 'Deactivate ' + row.name + '?',
        message: 'It will no longer be offered on new documents. Existing documents keep it.',
        confirmText: 'Deactivate', danger: true,
    });
    if (!confirmed) return;
    const [ok, result] = await DRP.request('DELETE', DRP.ctx.urls.tax_rates + row.id + '/');
    if (ok) { DRP.toast('Tax rate deactivated.'); taxTable.reload(); } else { DRP.toast(DRP.errorText(result), 'danger'); }
}

async function reactivateTax(row) {
    const [ok, result] = await DRP.request('PUT', DRP.ctx.urls.tax_rates + row.id + '/', { active: true });
    if (ok) { DRP.toast('Tax rate reactivated.'); taxTable.reload(); } else { DRP.toast(DRP.errorText(result), 'danger'); }
}
