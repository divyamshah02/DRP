// Dashboard: figures for each module the user can see across the whole organization,
// followed by a card per organization overview figure.
function DashboardInit() {
    renderOrganizationCards();
    loadDashboard();
}

async function loadDashboard() {
    const [ok, result] = await DRP.request('GET', DRP.ctx.urls.dashboard_data);
    document.getElementById('dashboard-loading').remove();
    if (!ok) {
        const box = document.getElementById('dashboard-error');
        box.textContent = DRP.errorText(result);
        box.classList.remove('d-none');
        return;
    }
    const data = result.data;
    document.getElementById('dashboard-date').textContent = ' \u00b7 ' + new Date(data.date + 'T12:00:00').toLocaleDateString(undefined, { weekday: 'long', day: 'numeric', month: 'long' });
    renderAttention(data.attention);

    const container = document.getElementById('dashboard-sections');
    const builders = [['sales', 'Sales', salesSection], ['procurement', 'Procurement', procurementSection], ['production', 'Production', productionSection],
                      ['inventory', 'Inventory', inventorySection], ['finance', 'Finance', financeSection], ['hr', 'HR & Workforce', hrSection]];
    const tabs = document.getElementById('dashboard-tabs');
    builders.forEach(function (entry) {
        const section = data.sections[entry[0]];
        if (!section) return;
        const pane = DRP.el('div', { class: 'drp-dash-pane', id: 'pane-' + entry[0], role: 'tabpanel', 'aria-labelledby': 'tab-' + entry[0], hidden: true }, entry[2](section));
        container.append(pane);
        tabs.append(DRP.el('li', { class: 'nav-item', role: 'presentation' }, DRP.el('button', {
            type: 'button', class: 'nav-link', role: 'tab', id: 'tab-' + entry[0], 'data-pane': entry[0], 'aria-selected': 'false', 'aria-controls': 'pane-' + entry[0], tabindex: '-1' }, entry[1])));
    });
    setupTabs(tabs);
}

// Tabs: one pane at a time, the choice kept in the address (#sales) so a refresh or shared link opens the same tab.
function setupTabs(tabs) {
    const buttons = function () { return Array.from(tabs.querySelectorAll('[role="tab"]')); };
    const show = function (key, focus) {
        buttons().forEach(function (b) {
            const on = b.dataset.pane === key;
            b.classList.toggle('active', on);
            b.setAttribute('aria-selected', on ? 'true' : 'false');
            b.tabIndex = on ? 0 : -1;
            document.getElementById('pane-' + b.dataset.pane).hidden = !on;
            if (on && focus) b.focus();
        });
        window.history.replaceState(null, '', key === 'overview' ? window.location.pathname : '#' + key);
    };
    tabs.addEventListener('click', function (event) {
        const button = event.target.closest('[role="tab"]');
        if (button) show(button.dataset.pane);
    });
    tabs.addEventListener('keydown', function (event) {
        const all = buttons();
        const index = all.findIndex(function (b) { return b === document.activeElement; });
        if (index < 0) return;
        const move = { ArrowRight: 1, ArrowLeft: -1 }[event.key];
        if (move) { event.preventDefault(); show(all[(index + move + all.length) % all.length].dataset.pane, true); }
        if (event.key === 'Home') { event.preventDefault(); show(all[0].dataset.pane, true); }
        if (event.key === 'End') { event.preventDefault(); show(all[all.length - 1].dataset.pane, true); }
    });
    const wanted = window.location.hash.replace('#', '');
    show(buttons().some(function (b) { return b.dataset.pane === wanted; }) ? wanted : 'overview');
}

// ---- Pieces -----------------------------------------------------------------
function renderAttention(items) {
    if (!items.length) return;
    document.getElementById('attention-section').classList.remove('d-none');
    document.getElementById('attention-list').replaceChildren(...items.map(function (item) {
        return DRP.el('li', { class: 'list-group-item p-0' }, DRP.el('a', { class: 'drp-attention-row is-' + item.level, href: item.href }, [
            DRP.icon(item.level === 'info' ? 'info' : 'alert-circle'),
            DRP.el('span', { text: item.text }),
            item.amount ? DRP.el('span', { class: 'drp-attention-amount', text: DRP.fmt.money(item.amount) }) : null,
            DRP.icon('arrow-right'),
        ]));
    }));
}

function sectionHead(title, linkText, href) {
    return DRP.el('div', { class: 'drp-dash-head' }, [
        DRP.el('h2', { class: 'drp-section-title', text: title }),
        href ? DRP.el('a', { href: href, text: linkText }) : null,
    ]);
}

function delta(change) {
    if (change === null || change === undefined) return DRP.el('span', { class: 'drp-stat-sub', text: 'Nothing to compare with yet' });
    const up = change >= 0;
    return DRP.el('span', { class: 'drp-delta ' + (up ? 'is-up' : 'is-down') }, [
        DRP.el('span', { text: (up ? '+' : '') + change + '%' }), DRP.el('span', { class: 'drp-stat-sub', text: 'vs last month' })]);
}

function statCard(label, value, sub, href, options) {
    const opts = options || {};
    return DRP.el('div', { class: 'col-sm-6 col-xl-3' }, DRP.el(href ? 'a' : 'div', { class: 'drp-stat', href: href || null }, [
        DRP.el('span', { class: 'drp-eyebrow', text: label }),
        DRP.el('span', { class: 'drp-stat-value' + (opts.money ? ' drp-stat-value-md' : ''), text: value }),
        sub,
    ]));
}

function subText(text, danger) {
    return DRP.el('span', { class: 'drp-stat-sub' + (danger ? ' is-danger' : ''), text: text });
}

function monthlyChart(title, series) {
    const peak = Math.max(1, ...series.map(function (point) { return Math.abs(Number(point.value)); }));
    const description = series.map(function (point) { return point.label + ': ' + DRP.fmt.money(point.value); }).join(', ');
    return DRP.el('div', { class: 'card h-100' }, [
        DRP.el('div', { class: 'card-header' }, DRP.el('h3', { class: 'drp-panel-title', text: title })),
        DRP.el('div', { class: 'card-body' }, DRP.el('div', { class: 'drp-chart', role: 'img', 'aria-label': title + '. ' + description },
            series.map(function (point, index) {
                const height = Math.max(Math.round(Math.abs(Number(point.value)) / peak * 100), Number(point.value) ? 3 : 0);
                return DRP.el('div', { class: 'drp-chart-col' + (index === series.length - 1 ? ' is-current' : '') + (Number(point.value) < 0 ? ' is-negative' : '') }, [
                    DRP.el('span', { class: 'drp-chart-value', text: Number(point.value) ? DRP.fmt.number(point.value, 0) : '' }),
                    DRP.el('div', { class: 'drp-chart-bar', style: 'height:' + height + '%', title: point.label + ': ' + DRP.fmt.money(point.value) }),
                    DRP.el('span', { class: 'drp-chart-label', text: point.label }),
                ]);
            }))),
    ]);
}

function rankedList(title, rows, hrefOf, emptyText, format) {
    const peak = Math.max(1, ...rows.map(function (row) { return Number(row.value); }));
    const show = format || DRP.fmt.money;
    return DRP.el('div', { class: 'card h-100' }, [
        DRP.el('div', { class: 'card-header' }, DRP.el('h3', { class: 'drp-panel-title', text: title })),
        DRP.el('div', { class: 'card-body d-flex flex-column gap-3' }, rows.length ? rows.map(function (row) {
            const label = hrefOf && hrefOf(row) ? DRP.el('a', { href: hrefOf(row), text: row.name }) : DRP.el('span', { text: row.name });
            return DRP.el('div', { class: 'drp-hbar-row' }, [
                DRP.el('div', { class: 'drp-hbar-meta' }, [label, DRP.el('span', { text: show(row.value) })]),
                DRP.el('div', { class: 'drp-hbar-track' }, DRP.el('div', { class: 'drp-hbar-fill', style: 'width:' + Math.round(Number(row.value) / peak * 100) + '%' })),
            ]);
        }) : [DRP.el('p', { class: 'text-muted small mb-0', text: emptyText })]),
    ]);
}

// ---- Sales ------------------------------------------------------------------
function salesSection(data) {
    const root = DRP.el('section', { class: 'drp-dash-section', 'aria-labelledby': 'dash-sales' });
    root.append(DRP.el('div', { class: 'drp-dash-head' }, [
        DRP.el('h2', { class: 'drp-section-title', id: 'dash-sales', text: 'Sales' }),
        DRP.can('sales.invoice.view') ? DRP.el('a', { href: '/sales/invoices/', text: 'View invoices' }) : null]));

    const cards = [];
    if (data.invoiced) {
        cards.push(statCard('Invoiced this month', DRP.fmt.money(data.invoiced.value), delta(data.invoiced.change), '/sales/invoices/', { money: true }));
        cards.push(statCard('Collected this month', DRP.fmt.money(data.collected.value), delta(data.collected.change), '/sales/invoices/', { money: true }));
        const owed = data.receivables;
        cards.push(statCard('Customers owe you', DRP.fmt.money(owed.value),
            owed.overdue_count ? subText(DRP.fmt.money(owed.overdue) + ' overdue on ' + owed.overdue_count + (owed.overdue_count === 1 ? ' invoice' : ' invoices'), true)
                               : subText(owed.count ? 'Nothing is overdue' : 'No open invoices'),
            DRP.can('sales.report.view') ? '/sales/reports/receivables/' : '/sales/invoices/', { money: true }));
    }
    if (data.orders) {
        cards.push(statCard('Orders to deliver', DRP.fmt.number(data.orders.open, 0),
            data.orders.late ? subText(data.orders.late + ' past the delivery date', true) : subText('All on schedule'),
            DRP.can('sales.report.view') ? '/sales/reports/pending-deliveries/' : '/sales/orders/'));
    }
    root.append(DRP.el('div', { class: 'row g-3 mb-3' }, cards));

    if (data.monthly) {
        root.append(DRP.el('div', { class: 'row g-3' }, [
            DRP.el('div', { class: 'col-lg-7' }, monthlyChart('Net invoiced, last 6 months', data.monthly)),
            DRP.el('div', { class: 'col-lg-5' }, rankedList('Top customers this year', data.top_customers,
                DRP.can('sales.customer.view') ? function (row) { return '/sales/customers/' + row.id + '/'; } : null, 'No invoices issued this year yet.')),
        ]));
    }
    return root;
}

// ---- Procurement ------------------------------------------------------------
function procurementSection(data) {
    const root = DRP.el('section', { class: 'drp-dash-section', 'aria-labelledby': 'dash-procurement' });
    root.append(DRP.el('div', { class: 'drp-dash-head' }, [
        DRP.el('h2', { class: 'drp-section-title', id: 'dash-procurement', text: 'Procurement' }),
        DRP.can('procurement.order.view') ? DRP.el('a', { href: '/procurement/orders/', text: 'View purchase orders' }) : null]));

    const cards = [];
    if (data.ordered) {
        cards.push(statCard('Ordered this month', DRP.fmt.money(data.ordered.value), delta(data.ordered.change), '/procurement/orders/', { money: true }));
        cards.push(statCard('Open purchase orders', DRP.fmt.number(data.open_orders.count, 0),
            subText(DRP.fmt.money(data.open_orders.value) + ' still to arrive'), '/procurement/orders/'));
        cards.push(statCard('Late deliveries', DRP.fmt.number(data.open_orders.late, 0),
            data.open_orders.late ? subText('Past the expected date', true) : subText('Nothing is late'),
            DRP.can('procurement.report.view') ? '/procurement/reports/pending-deliveries/' : '/procurement/orders/'));
    }
    if (data.requests_waiting !== undefined) {
        cards.push(statCard('Requests waiting', DRP.fmt.number(data.requests_waiting, 0),
            subText(data.requests_waiting ? 'Submitted, not yet decided' : 'Nothing to approve'), '/procurement/requests/?status=submitted'));
    }
    root.append(DRP.el('div', { class: 'row g-3 mb-3' }, cards));

    if (data.monthly) {
        root.append(DRP.el('div', { class: 'row g-3' }, [
            DRP.el('div', { class: 'col-lg-7' }, monthlyChart('Ordered, last 6 months', data.monthly)),
            DRP.el('div', { class: 'col-lg-5' }, rankedList('Top vendors this year', data.top_vendors,
                DRP.can('procurement.vendor.view') ? function (row) { return '/procurement/vendors/' + row.id + '/'; } : null, 'Nothing has been ordered this year yet.')),
        ]));
    }
    return root;
}

// ---- Production -------------------------------------------------------------
function productionSection(data) {
    const root = DRP.el('section', { class: 'drp-dash-section', 'aria-labelledby': 'dash-production' });
    root.append(DRP.el('div', { class: 'drp-dash-head' }, [
        DRP.el('h2', { class: 'drp-section-title', id: 'dash-production', text: 'Production' }),
        DRP.el('a', { href: '/production/work-orders/', text: 'View work orders' })]));
    root.append(DRP.el('div', { class: 'row g-3 mb-3' }, [
        statCard('In progress', DRP.fmt.number(data.in_progress, 0), subText(data.released + ' released, waiting to start'), '/production/work-orders/?status=in_progress'),
        statCard('Late work orders', DRP.fmt.number(data.late, 0), data.late ? subText('Past their due date', true) : subText('Nothing is late'), '/production/work-orders/?late=true'),
        statCard('Made this month', DRP.fmt.number(data.units_this_month, 0), subText(data.completed_this_month + (data.completed_this_month === 1 ? ' work order completed' : ' work orders completed')), '/production/work-orders/?status=completed'),
        data.short_materials !== undefined
            ? statCard('Materials short', DRP.fmt.number(data.short_materials, 0), data.short_materials ? subText('For open work orders', true) : subText('Everything is covered'), '/production/reports/materials/')
            : statCard('Drafts', DRP.fmt.number(data.draft, 0), subText('Not released yet'), '/production/work-orders/?status=draft'),
    ]));
    root.append(DRP.el('div', { class: 'card' }, [
        DRP.el('div', { class: 'card-header' }, DRP.el('h3', { class: 'drp-panel-title', text: 'Open work orders' })),
        data.recent.length ? DRP.el('div', { class: 'drp-table-wrap' }, DRP.el('table', { class: 'table align-middle mb-0' }, [
            DRP.el('thead', {}, DRP.el('tr', {}, ['Work order', 'Making', 'Progress', 'Due', 'Status'].map(function (h, i) { return DRP.el('th', { scope: 'col', class: i === 2 ? 'drp-num' : '', text: h }); }))),
            DRP.el('tbody', {}, data.recent.map(function (o) {
                return DRP.el('tr', {}, [
                    DRP.el('td', {}, DRP.docLink(o.number, '/production/work-orders/' + o.id + '/')), DRP.el('td', { text: o.item }),
                    DRP.el('td', { class: 'drp-num', text: DRP.fmt.quantity(o.produced) + ' / ' + DRP.fmt.quantity(o.quantity) + ' ' + o.unit }),
                    DRP.el('td', { class: 'text-nowrap', text: o.due_date ? DRP.fmt.dateOnly(o.due_date) : '—' }),
                    DRP.el('td', {}, DRP.statusBadge(o.status, o.status_label, { released: 'primary', in_progress: 'warning' })),
                ]);
            })),
        ])) : DRP.el('div', { class: 'card-body' }, DRP.el('p', { class: 'text-muted small mb-0', text: 'No work order is open.' })),
    ]));
    return root;
}

// ---- Inventory ----------------------------------------------------------------
function inventorySection(data) {
    const root = DRP.el('section', { class: 'drp-dash-section', 'aria-labelledby': 'dash-inventory' });
    root.append(DRP.el('div', { class: 'drp-dash-head' }, [
        DRP.el('h2', { class: 'drp-section-title', id: 'dash-inventory', text: 'Inventory' }),
        DRP.el('a', { href: '/inventory/stock/', text: 'View stock' })]));

    root.append(DRP.el('div', { class: 'row g-3 mb-3' }, [
        statCard('Stock value', DRP.fmt.money(data.stock_value), subText('At average cost'), '/inventory/stock/', { money: true }),
        statCard('Active items', DRP.fmt.number(data.item_count, 0), subText('In ' + data.warehouse_count + (data.warehouse_count === 1 ? ' warehouse' : ' warehouses')), '/inventory/items/'),
        statCard('Low stock', DRP.fmt.number(data.low_count, 0),
            data.low_count ? subText('At or below the reorder level', true) : subText('Everything is stocked'), '/inventory/stock/'),
    ]));

    const lowCard = DRP.el('div', { class: 'card h-100' }, [
        DRP.el('div', { class: 'card-header' }, DRP.el('h3', { class: 'drp-panel-title', text: 'Items to reorder' })),
        data.low_items.length
            ? DRP.el('div', { class: 'drp-table-wrap' }, DRP.el('table', { class: 'table align-middle mb-0' }, [
                DRP.el('thead', {}, DRP.el('tr', {}, [
                    DRP.el('th', { scope: 'col', text: 'Item' }), DRP.el('th', { scope: 'col', class: 'drp-num', text: 'On hand' }), DRP.el('th', { scope: 'col', class: 'drp-num', text: 'Reorder at' })])),
                DRP.el('tbody', {}, data.low_items.map(function (item) {
                    return DRP.el('tr', {}, [
                        DRP.el('td', {}, DRP.el('div', {}, [DRP.el('span', { class: 'drp-cell-title', text: item.name }), DRP.el('span', { class: 'drp-cell-sub font-monospace', text: item.sku })])),
                        DRP.el('td', { class: 'drp-num ' + (Number(item.on_hand) <= 0 ? 'text-danger fw-semibold' : ''), text: DRP.fmt.quantity(item.on_hand) + ' ' + item.unit }),
                        DRP.el('td', { class: 'drp-num', text: DRP.fmt.quantity(item.reorder_level) }),
                    ]);
                })),
            ]))
            : DRP.el('div', { class: 'card-body' }, DRP.el('p', { class: 'text-muted small mb-0', text: 'No item is running low.' })),
    ]);
    root.append(DRP.el('div', { class: 'row g-3' }, [
        DRP.el('div', { class: 'col-lg-7' }, lowCard),
        DRP.el('div', { class: 'col-lg-5' }, rankedList('Stock value by warehouse', data.by_warehouse, null, 'No stock on hand yet.')),
    ]));
    return root;
}

function renderOrganizationCards() {
    const cards = [
        { permission: 'core.user.view', label: 'Active users', url: DRP.ctx.urls.users, page: '/users/', params: { active: 'true' } },
        { permission: 'core.branch.view', label: 'Active branches', url: DRP.ctx.urls.branches, page: '/branches/', params: { active: 'true' } },
        { permission: 'core.department.view', label: 'Active departments', url: DRP.ctx.urls.departments, page: '/departments/', params: { active: 'true' } },
    ].filter(function (card) { return DRP.can(card.permission); });

    if (!cards.length) return;
    const section = document.getElementById('stats-section');
    const grid = document.getElementById('stats');
    section.hidden = false;

    cards.forEach(function (card) {
        const value = DRP.el('span', { class: 'drp-stat-value' }, DRP.el('span', { class: 'drp-skeleton', style: 'width:3rem;height:2rem' }));
        grid.append(DRP.el('div', { class: 'col-sm-6 col-lg-4' },
            DRP.el('a', { class: 'drp-stat', href: card.page }, [
                DRP.el('span', { class: 'drp-eyebrow', text: card.label }),
                value,
                DRP.el('span', { class: 'drp-stat-link' }, ['View all', DRP.icon('arrow-right')]),
            ])));
        load(card, value);
    });
}

async function load(card, valueEl) {
    const [ok, result] = await DRP.request('GET', DRP.url(card.url, Object.assign({ page_size: 1 }, card.params)));
    valueEl.textContent = ok ? DRP.fmt.number(result.data.count, 0) : '—';
}


// ---- Finance ------------------------------------------------------------------
function financeSection(data) {
    const root = DRP.el('section', { class: 'drp-dash-section', 'aria-labelledby': 'dash-finance' });
    root.append(DRP.el('div', { class: 'drp-dash-head' }, [
        DRP.el('h2', { class: 'drp-section-title', id: 'dash-finance', text: 'Finance' }),
        DRP.can('finance.report.view') ? DRP.el('a', { href: '/finance/reports/profit-and-loss/', text: 'View profit and loss' }) : null]));
    root.append(DRP.el('div', { class: 'row g-3 mb-3' }, [
        statCard('Cash and bank', DRP.fmt.money(data.cash), subText('In the books today'), '/finance/accounts/', { money: true }),
        statCard('Receivables', DRP.fmt.money(data.receivable), subText('Owed to you by customers'), '/finance/accounts/', { money: true }),
        statCard('Payables', DRP.fmt.money(data.payable), data.bills.overdue ? subText(data.bills.overdue + ' bill(s) overdue', true) : subText(data.bills.open + ' open bill(s)'), '/finance/bills/', { money: true }),
        statCard('Profit this month', DRP.fmt.money(data.profit.value), delta(data.profit.change), '/finance/reports/profit-and-loss/', { money: true }),
    ]));
    root.append(DRP.el('div', { class: 'row g-3' }, [
        DRP.el('div', { class: 'col-lg-7' }, monthlyChart('Profit, last 6 months', data.monthly)),
        DRP.el('div', { class: 'col-lg-5' }, rankedList('This month', [{ name: 'Income', value: data.profit.income }, { name: 'Expenses', value: data.profit.expenses }], null, 'Nothing posted yet.')),
    ]));
    return root;
}

// ---- HR ------------------------------------------------------------------------
function hrSection(data) {
    const root = DRP.el('section', { class: 'drp-dash-section', 'aria-labelledby': 'dash-hr' });
    root.append(DRP.el('div', { class: 'drp-dash-head' }, [
        DRP.el('h2', { class: 'drp-section-title', id: 'dash-hr', text: 'People' }), DRP.el('a', { href: '/hr/employees/', text: 'View employees' })]));
    const cards = [
        statCard('Headcount', DRP.fmt.number(data.headcount, 0), subText(data.joined_this_month ? data.joined_this_month + ' joined this month' : 'Active employees'), '/hr/employees/'),
        statCard('In today', DRP.fmt.number(data.today.present, 0), subText(data.today.absent + ' absent, ' + data.today.on_leave + ' on leave'), DRP.can('hr.attendance.view') ? '/hr/attendance/' : null),
    ];
    if (data.assets) cards.push(statCard('Assets in use', DRP.fmt.number(data.assets.assigned, 0), subText(data.assets.available + ' available' + (data.assets.in_repair ? ', ' + data.assets.in_repair + ' in repair' : '')), '/hr/assets/'));
    if (data.pending_leave !== undefined) cards.push(statCard('Leave to decide', DRP.fmt.number(data.pending_leave, 0), data.pending_leave ? subText('Waiting for a decision', true) : subText('Nothing waiting'), '/hr/leave/?status=pending'));
    if (data.payroll !== undefined) {
        cards.push(statCard('Latest payroll', data.payroll ? DRP.fmt.money(data.payroll.net) : '—',
            subText(data.payroll ? data.payroll.period + ' · ' + data.payroll.status_label : 'No payroll run yet'), data.payroll ? '/hr/payroll/' + data.payroll.id + '/' : '/hr/payroll/', { money: true }));
    }
    root.append(DRP.el('div', { class: 'row g-3 mb-3' }, cards));
    root.append(DRP.el('div', { class: 'row g-3' }, [DRP.el('div', { class: 'col-lg-6' }, rankedList('People by department', data.departments, null, 'No employees yet.', function (v) { return DRP.fmt.number(v, 0); }))]));
    return root;
}
