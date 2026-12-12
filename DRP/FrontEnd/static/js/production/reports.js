function MaterialRequirementsInit() {
    const onlyShort = DRP.el('input', { type: 'checkbox', class: 'form-check-input', id: 'only-short' });
    document.getElementById('report-filter-fields').replaceChildren(
        DRP.el('div', { class: 'form-check' }, [onlyShort, DRP.el('label', { class: 'form-check-label', for: 'only-short', text: 'Only materials that are short' })]),
        DRP.el('button', { type: 'submit', class: 'btn btn-primary' }, 'Refresh'),
        DRP.el('button', { type: 'button', class: 'btn btn-outline-secondary', onClick: function () { window.print(); } }, [DRP.icon('printer'), ' Print']));
    const run = async function () {
        const root = document.getElementById('report-root');
        const error = document.getElementById('report-error');
        error.classList.add('d-none');
        const [ok, result] = await DRP.request('GET', DRP.url(DRP.ctx.urls.prod_report_materials, onlyShort.checked ? { short: 'true' } : {}));
        if (!ok) { error.textContent = DRP.errorText(result); error.classList.remove('d-none'); root.replaceChildren(); return; }
        const rows = result.data.results;
        root.replaceChildren(DRP.el('div', { class: 'card' }, rows.length
            ? DRP.el('div', { class: 'drp-table-wrap' }, DRP.el('table', { class: 'table align-middle mb-0' }, [
                DRP.el('thead', {}, DRP.el('tr', {}, [['Material', ''], ['Needed', 'drp-num'], ['On hand', 'drp-num'], ['Short by', 'drp-num'], ['Needed by', ''], ['Work orders', '']]
                    .map(function (h) { return DRP.el('th', { scope: 'col', class: h[1], text: h[0] }); }))),
                DRP.el('tbody', {}, rows.map(function (r) {
                    return DRP.el('tr', {}, [
                        DRP.el('td', {}, DRP.el('div', {}, [DRP.el('span', { class: 'drp-cell-title', text: r.name }), DRP.el('span', { class: 'drp-cell-sub font-monospace', text: r.sku })])),
                        DRP.el('td', { class: 'drp-num', text: DRP.fmt.quantity(r.needed) + ' ' + r.unit }),
                        DRP.el('td', { class: 'drp-num', text: DRP.fmt.quantity(r.on_hand) }),
                        DRP.el('td', { class: 'drp-num ' + (Number(r.short) > 0 ? 'text-danger fw-semibold' : ''), text: Number(r.short) > 0 ? DRP.fmt.quantity(r.short) : '—' }),
                        DRP.el('td', { class: 'text-nowrap', text: r.earliest_due ? DRP.fmt.dateOnly(r.earliest_due) : '—' }),
                        DRP.el('td', { text: r.work_orders.join(', ') }),
                    ]);
                })),
            ]))
            : DRP.el('div', { class: 'drp-state' }, DRP.el('p', { class: 'text-muted mb-0', text: onlyShort.checked ? 'Nothing is short.' : 'No open work order needs materials.' }))));
    };
    document.getElementById('report-filters').addEventListener('submit', function (event) { event.preventDefault(); run(); });
    run();
}
