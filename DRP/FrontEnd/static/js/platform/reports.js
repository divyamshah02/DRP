// The management summary: key figures for a period, one block per module the reader may see.
async function SummaryInit() {
    const today = new Date().toLocaleDateString('en-CA');
    const first = today.slice(0, 8) + '01';
    const from = document.getElementById('range-from');
    const to = document.getElementById('range-to');
    from.value = first;
    to.value = today;
    const presets = {
        'This month': function () { return [first, today]; },
        'Last month': function () {
            const d = new Date(); const start = new Date(d.getFullYear(), d.getMonth() - 1, 1); const end = new Date(d.getFullYear(), d.getMonth(), 0);
            return [start.toLocaleDateString('en-CA'), end.toLocaleDateString('en-CA')];
        },
        'This year': function () { return [today.slice(0, 4) + '-01-01', today]; },
    };
    document.getElementById('range-presets').replaceChildren(...Object.keys(presets).map(function (name) {
        return DRP.el('button', { type: 'button', class: 'btn btn-sm btn-outline-secondary', onClick: function () { const r = presets[name](); from.value = r[0]; to.value = r[1]; load(); } }, name);
    }));
    from.addEventListener('change', load);
    to.addEventListener('change', load);
    document.getElementById('btn-print').addEventListener('click', function () { window.print(); });
    load();
}

function figure(label, value, hint, tone) {
    return DRP.el('div', { class: 'col-sm-6 col-xl-3' }, DRP.el('div', { class: 'drp-stat h-100' }, [
        DRP.el('span', { class: 'drp-eyebrow', text: label }),
        DRP.el('span', { class: 'drp-stat-value drp-stat-value-md', text: value }),
        hint ? DRP.el('span', { class: 'drp-stat-sub' + (tone === 'danger' ? ' is-danger' : ''), text: hint }) : null]));
}

function block(title, link, cards) {
    return DRP.el('section', { class: 'drp-dash-section', 'aria-label': title }, [
        DRP.el('div', { class: 'drp-dash-head' }, [DRP.el('h2', { class: 'drp-section-title', text: title }), link ? DRP.el('a', { href: link[0], text: link[1] }) : null]),
        DRP.el('div', { class: 'row g-3' }, cards)]);
}

async function load() {
    const from = document.getElementById('range-from').value;
    const to = document.getElementById('range-to').value;
    const root = document.getElementById('summary-root');
    const error = document.getElementById('summary-error');
    error.classList.add('d-none');
    const [ok, result] = await DRP.request('GET', DRP.url(DRP.ctx.urls.core_report_summary, { date_from: from, date_to: to }));
    if (!ok) { error.textContent = DRP.errorText(result); error.classList.remove('d-none'); root.replaceChildren(); return; }
    const sections = result.data.sections;
    const m = DRP.fmt.money;
    const blocks = [];
    if (sections.sales) {
        const s = sections.sales;
        blocks.push(block('Sales', ['/sales/invoices/', 'Invoices'], [
            figure('Invoiced', m(s.invoiced), s.invoice_count + (s.invoice_count === 1 ? ' invoice' : ' invoices')),
            figure('Credit notes', m(s.credited), 'Issued in the period'), figure('Collected', m(s.collected), 'Payments received'),
            figure('Orders confirmed', String(s.orders_confirmed), m(s.orders_value)),
            figure('Customers owe you', m(s.owed), s.overdue > 0 ? m(s.overdue) + ' overdue' : 'Nothing overdue', s.overdue > 0 ? 'danger' : null)]));
    }
    if (sections.procurement) {
        const p = sections.procurement;
        blocks.push(block('Procurement', ['/procurement/orders/', 'Purchase orders'], [
            figure('Ordered', m(p.ordered), p.order_count + (p.order_count === 1 ? ' order approved' : ' orders approved')),
            figure('Open orders', String(p.open_orders), m(p.open_value) + ' still to arrive')]));
    }
    if (sections.finance) {
        const f = sections.finance;
        blocks.push(block('Finance', ['/finance/reports/profit-and-loss/', 'Profit and loss'], [
            figure('Income', m(f.income)), figure('Expenses', m(f.expenses)), figure('Net profit', m(f.net_profit), f.net_profit < 0 ? 'A loss for the period' : '', f.net_profit < 0 ? 'danger' : null),
            figure('Cash and bank', m(f.cash), 'At the end of the period'), figure('Receivable', m(f.receivable)), figure('Payable', m(f.payable))]));
    }
    if (sections.inventory) {
        const i = sections.inventory;
        blocks.push(block('Inventory', ['/inventory/stock/', 'Stock'], [figure('Stock value', m(i.stock_value), 'At average cost'), figure('Active items', String(i.items))]));
    }
    if (sections.hr) {
        const h = sections.hr;
        const cards = [figure('Headcount', String(h.headcount), 'Active employees'), figure('Leave taken', DRP.fmt.quantity(h.leave_days) + ' days', 'Approved, starting in the period')];
        if (h.payroll_net !== undefined) cards.push(figure('Payroll', m(h.payroll_net), 'Net pay of runs in the period'));
        blocks.push(block('People', ['/hr/employees/', 'Employees'], cards));
    }
    if (sections.production) {
        const p = sections.production;
        blocks.push(block('Production', ['/production/work-orders/', 'Work orders'], [
            figure('Completed', String(p.completed), 'Work orders finished'), figure('Units made', DRP.fmt.quantity(p.units)), figure('In progress', String(p.in_progress), 'Released or running')]));
    }
    document.getElementById('summary-range').textContent = DRP.fmt.dateOnly(from) + ' to ' + DRP.fmt.dateOnly(to);
    root.replaceChildren(...(blocks.length ? blocks : [DRP.el('div', { class: 'card' }, DRP.el('div', { class: 'drp-state' }, [
        DRP.el('h3', { text: 'Nothing to show' }), DRP.el('p', { class: 'text-muted small mb-0', text: 'Your role does not include company-wide figures for any module that is switched on.' })]))]));
}
