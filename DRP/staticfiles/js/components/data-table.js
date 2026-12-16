// DRP.DataTable - a server-paged table with search, filters, sorting, loading, empty and error states.
//
//   const table = new DRP.DataTable({
//       el: '#users-table',                    // a .card element to fill
//       url: DRP.ctx.urls.users,               // list API returning {results, count, page, total_pages, ...}
//       columns: [{ key: 'name', label: 'Name', sort: 'name', render: (row) => Node | string }],
//       filters: [{ key: 'active', label: 'All statuses', options: [{ value: 'true', label: 'Active' }] }],
//       actions: (row) => [{ label, icon, onClick, danger, hidden }],   // per-row buttons
//       toolbarActions: [buttonNode],
//       empty: { title, text, actionLabel, onAction },
//       searchPlaceholder: 'Search users',
//       noSearch: true,                        // hide the search box
//       noExport: true,                        // hide the Export CSV button every table has
//   });
//   table.reload();
//
// Filter `options` can be an array or a function returning a promise of one.
DRP.DataTable = class {
    constructor(config) {
        this.cfg = Object.assign({ pageSize: 15, filters: [], params: {}, searchPlaceholder: 'Search', toolbarActions: [] }, config);
        this.root = document.querySelector(this.cfg.el);
        this.state = { page: 1, search: '', ordering: this.cfg.defaultOrdering || '', filters: {} };
        this.requestId = 0;
        this.hasLoaded = false;
        this._build();
        this.load();
    }

    _build() {
        const cfg = this.cfg;
        let searchTimer = null;

        const searchInput = DRP.el('input', {
            type: 'search', class: 'form-control', placeholder: cfg.searchPlaceholder,
            'aria-label': cfg.searchPlaceholder, autocomplete: 'off',
        });
        searchInput.addEventListener('input', () => {
            clearTimeout(searchTimer);
            searchTimer = setTimeout(() => {
                this.state.search = searchInput.value.trim();
                this.state.page = 1;
                this.load();
            }, 300);
        });
        this.searchInput = searchInput;

        const filterBox = DRP.el('div', { class: 'drp-toolbar-filters' });
        this.filterSelects = {};
        cfg.filters.forEach((filter) => {
            if (filter.type === 'date') {
                const date = DRP.el('input', { type: 'date', class: 'form-control', 'aria-label': filter.label, title: filter.label });
                date.addEventListener('change', () => { this.state.filters[filter.key] = date.value; this.state.page = 1; this.load(); });
                this.filterSelects[filter.key] = date;
                filterBox.append(DRP.el('label', { class: 'drp-date-filter' }, [DRP.el('span', { text: filter.label }), date]));
                return;
            }
            const select = DRP.el('select', { class: 'form-select', 'aria-label': filter.label },
                DRP.el('option', { value: '', text: filter.label }));
            select.addEventListener('change', () => {
                this.state.filters[filter.key] = select.value;
                this.state.page = 1;
                this.load();
            });
            this.filterSelects[filter.key] = select;
            filterBox.append(select);
            // A link such as /sales/invoices/?overdue=true opens the table already filtered.
            if (!filter.value) filter.value = new URLSearchParams(window.location.search).get(filter.key) || '';
            if (filter.value) this.state.filters[filter.key] = filter.value;
            Promise.resolve(typeof filter.options === 'function' ? filter.options() : filter.options)
                .then((options) => {
                    (options || []).forEach((o) => select.append(DRP.el('option', { value: o.value, text: o.label })));
                    if (filter.value) select.value = filter.value;
                });
        });

        this.toolbar = DRP.el('div', { class: 'drp-table-toolbar' }, [
            cfg.noSearch ? DRP.el('div') : DRP.el('div', { class: 'drp-search' }, [DRP.icon('search'), searchInput]),
            filterBox,
            DRP.el('div', { class: 'drp-toolbar-actions' }, cfg.toolbarActions),
        ]);

        this.head = DRP.el('tr');
        cfg.columns.forEach((col) => {
            const th = DRP.el('th', { scope: 'col', class: col.class });
            if (col.sort) {
                const btn = DRP.el('button', { type: 'button', class: 'drp-sort' }, [col.label, DRP.icon('sort')]);
                btn.addEventListener('click', () => this._sortBy(col.sort));
                th.append(btn);
                th.dataset.sort = col.sort;
            } else {
                th.textContent = col.label;
            }
            this.head.append(th);
        });
        if (cfg.actions) this.head.append(DRP.el('th', { scope: 'col', class: 'text-end' }, DRP.el('span', { class: 'visually-hidden', text: 'Actions' })));

        this.body = DRP.el('tbody');
        this.table = DRP.el('table', { class: 'table table-hover align-middle' }, [DRP.el('thead', {}, this.head), this.body]);
        this.stateBox = DRP.el('div');
        this.wrap = DRP.el('div', { class: 'drp-table-wrap' }, this.table);
        this.footer = DRP.el('div', { class: 'drp-table-footer' });

        this.root.replaceChildren(this.toolbar, this.wrap, this.stateBox, this.footer);
        this._markSort();
    }

    _sortBy(field) {
        const current = this.state.ordering;
        this.state.ordering = current === field ? '-' + field : field;
        this.state.page = 1;
        this._markSort();
        this.load();
    }

    _markSort() {
        const ordering = this.state.ordering;
        this.head.querySelectorAll('th[data-sort]').forEach((th) => {
            const field = th.dataset.sort;
            if (ordering === field) th.setAttribute('aria-sort', 'ascending');
            else if (ordering === '-' + field) th.setAttribute('aria-sort', 'descending');
            else th.removeAttribute('aria-sort');
        });
    }

    _isFiltered() {
        return Boolean(this.state.search) || Object.values(this.state.filters).some(Boolean);
    }

    reload() { return this.load(); }

    async load() {
        const requestId = ++this.requestId;
        const params = Object.assign({}, this.cfg.params, this.state.filters, {
            page: this.state.page, page_size: this.cfg.pageSize,
            search: this.state.search, ordering: this.state.ordering,
        });

        if (!this.hasLoaded) this._showSkeleton();
        this.wrap.classList.add('is-loading');
        this.wrap.setAttribute('aria-busy', 'true');

        const [ok, result] = await DRP.request('GET', DRP.url(this.cfg.url, params));
        if (requestId !== this.requestId) return; // a newer request replaced this one

        this.wrap.classList.remove('is-loading');
        this.wrap.removeAttribute('aria-busy');

        if (!ok) { this._showError(DRP.errorText(result)); return; }

        this.hasLoaded = true;
        const data = result.data;
        this.state.page = data.page;
        if (data.count === 0) { this._showEmpty(); return; }

        this.stateBox.replaceChildren();
        this.wrap.hidden = false;
        this.body.replaceChildren(...data.results.map((row) => this._row(row)));
        this._renderFooter(data);
    }

    _row(row) {
        const tr = DRP.el('tr');
        this.cfg.columns.forEach((col) => {
            const value = col.render ? col.render(row) : row[col.key];
            tr.append(DRP.el('td', { class: col.class }, value === null || value === undefined || value === '' ? '—' : value));
        });
        if (this.cfg.actions) {
            const buttons = this.cfg.actions(row).filter((a) => !a.hidden).map((action) => {
                const btn = DRP.el('button', {
                    type: 'button', class: 'btn btn-icon' + (action.danger ? ' is-danger' : ''),
                    title: action.label, 'aria-label': action.label,
                }, DRP.icon(action.icon));
                btn.addEventListener('click', () => action.onClick(row));
                return btn;
            });
            tr.append(DRP.el('td', {}, DRP.el('div', { class: 'drp-row-actions' }, buttons)));
        }
        return tr;
    }

    _showSkeleton() {
        const cols = this.cfg.columns.length + (this.cfg.actions ? 1 : 0);
        const rows = Array.from({ length: 5 }, () => DRP.el('tr', {},
            Array.from({ length: cols }, () => DRP.el('td', {}, DRP.el('span', { class: 'drp-skeleton', style: 'height:1rem' })))));
        this.body.replaceChildren(...rows);
        this.wrap.hidden = false;
        this.stateBox.replaceChildren();
        this.footer.replaceChildren();
    }

    _showState(iconName, title, text, button, danger) {
        this.wrap.hidden = true;
        this.footer.replaceChildren();
        this.stateBox.replaceChildren(DRP.el('div', { class: 'drp-state' }, [
            DRP.el('div', { class: 'drp-state-icon' + (danger ? ' is-danger' : '') }, DRP.icon(iconName)),
            DRP.el('h3', { text: title }),
            DRP.el('p', { class: 'text-muted small mb-3', text: text }),
            button,
        ]));
    }

    _showEmpty() {
        if (this._isFiltered()) {
            const clear = DRP.el('button', { type: 'button', class: 'btn btn-outline-secondary btn-sm', text: 'Clear search and filters' });
            clear.addEventListener('click', () => {
                this.searchInput.value = '';
                this.state.search = '';
                Object.keys(this.state.filters).forEach((k) => { this.state.filters[k] = ''; this.filterSelects[k].value = ''; });
                this.state.page = 1;
                this.load();
            });
            this._showState('search', 'No results', 'Nothing matches your search or filters.', clear);
            return;
        }
        const empty = this.cfg.empty || { title: 'Nothing here yet', text: '' };
        let button = null;
        if (empty.actionLabel && empty.onAction) {
            button = DRP.el('button', { type: 'button', class: 'btn btn-primary btn-sm', text: empty.actionLabel });
            button.addEventListener('click', empty.onAction);
        }
        this._showState('inbox', empty.title, empty.text || '', button);
    }

    _showError(message) {
        const retry = DRP.el('button', { type: 'button', class: 'btn btn-outline-secondary btn-sm', text: 'Try again' });
        retry.addEventListener('click', () => this.load());
        this._showState('alert-circle', 'Could not load this list', message, retry, true);
    }

    _renderFooter(data) {
        const size = data.page_size;
        const from = (data.page - 1) * size + 1;
        const to = Math.min(data.page * size, data.count);
        const info = DRP.el('span', { text: 'Showing ' + from + ' to ' + to + ' of ' + data.count });

        const pager = DRP.el('div', { class: 'drp-pager' });
        if (data.total_pages > 1) {
            const go = (page, label, content, disabled, current) => {
                const btn = DRP.el('button', {
                    type: 'button', class: 'btn btn-sm ' + (current ? 'btn-primary' : 'btn-outline-secondary'),
                    'aria-label': label, 'aria-current': current ? 'page' : null, disabled: disabled,
                }, content);
                btn.addEventListener('click', () => { this.state.page = page; this.load(); });
                return btn;
            };
            pager.append(go(data.page - 1, 'Previous page', DRP.icon('chevron-left'), data.page <= 1, false));
            const start = Math.max(1, Math.min(data.page - 2, data.total_pages - 4));
            const end = Math.min(data.total_pages, start + 4);
            for (let p = start; p <= end; p++) pager.append(go(p, 'Page ' + p, String(p), false, p === data.page));
            pager.append(go(data.page + 1, 'Next page', DRP.icon('chevron-right'), data.page >= data.total_pages, false));
        }
        const exportMenu = this.cfg.noExport ? null : DRP.el('div', { class: 'dropdown dropup' }, [
            DRP.el('button', { type: 'button', class: 'btn btn-sm btn-outline-secondary dropdown-toggle', 'data-bs-toggle': 'dropdown', 'aria-expanded': 'false', 'data-export': '' },
                [DRP.icon('download'), ' Export']),
            DRP.el('ul', { class: 'dropdown-menu dropdown-menu-end' }, [
                DRP.el('li', {}, DRP.el('button', { type: 'button', class: 'dropdown-item', onClick: () => this.exportRows('csv') }, 'CSV file (.csv)')),
                DRP.el('li', {}, DRP.el('button', { type: 'button', class: 'dropdown-item', onClick: () => this.exportRows('xlsx') }, 'Excel file (.xlsx)')),
            ]),
        ]);
        this.footer.replaceChildren(info, DRP.el('div', { class: 'd-flex align-items-center gap-3' }, [exportMenu, pager]));
    }

    // Everything the table currently shows (all pages, current search and filters) as plain text rows.
    async _collectRows(cap) {
        const cfg = this.cfg;
        const base = Object.assign({}, cfg.params, this.state.filters, { search: this.state.search, ordering: this.state.ordering, page_size: 100 });
        const text = (value) => {
            if (value === null || value === undefined) return '';
            if (value instanceof Node) return value.textContent.replace(/\s+/g, ' ').trim();
            return String(value);
        };
        const columns = cfg.columns.filter((c) => c.label);
        const rows = [];
        let page = 1;
        let totalPages = 1;
        do {
            const [ok, result] = await DRP.request('GET', DRP.url(cfg.url, Object.assign({}, base, { page: page })));
            if (!ok) { DRP.toast(DRP.errorText(result), 'danger'); return null; }
            totalPages = result.data.total_pages;
            result.data.results.forEach((row) => {
                rows.push(columns.map((c) => text(c.export ? c.export(row) : (c.render ? c.render(row) : row[c.key]))));
            });
            page += 1;
        } while (page <= totalPages && rows.length < cap);
        return { labels: columns.map((c) => c.label), rows: rows.slice(0, cap), cut: rows.length > cap };
    }

    // Downloads the table as a CSV or an Excel file.
    async exportRows(kind) {
        const cap = kind === 'xlsx' ? 20000 : 5000;
        const button = this.footer.querySelector('[data-export]');
        if (button) button.disabled = true;
        try {
            const data = await this._collectRows(cap);
            if (!data) return;
            const title = (document.title.split('|')[0].trim() || 'Export');
            const name = title.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '') + '-' + new Date().toLocaleDateString('en-CA');
            if (kind === 'xlsx') {
                const [ok, result] = await DRP.download('POST', DRP.ctx.urls.core_exports, { title: title, columns: data.labels, rows: data.rows }, name + '.xlsx');
                if (!ok) { DRP.toast(DRP.errorText(result, 'The Excel file could not be created.'), 'danger'); return; }
            } else {
                // A spreadsheet runs a cell that starts with = + - @ as a formula, so those are made harmless.
                const cell = (value) => {
                    let out = String(value);
                    if (/^[=+\-@\t\r]/.test(out) && !/^-?\d+([.,]\d+)*$/.test(out)) out = "'" + out;
                    return '"' + out.replace(/"/g, '""') + '"';
                };
                const lines = [data.labels.map(cell).join(',')].concat(data.rows.map((r) => r.map(cell).join(',')));
                const blob = new Blob(['\ufeff' + lines.join('\r\n')], { type: 'text/csv;charset=utf-8' });
                const link = DRP.el('a', { href: URL.createObjectURL(blob), download: name + '.csv' });
                document.body.append(link);
                link.click();
                link.remove();
                setTimeout(() => URL.revokeObjectURL(link.href), 1000);
            }
            DRP.toast(data.cut ? 'Exported the first ' + cap + ' rows.' : 'Exported ' + data.rows.length + ' rows.');
        } finally {
            if (button) button.disabled = false;
        }
    }
};
