// DRP.Lookup - a search-as-you-type picker for records that are too many for a dropdown
// (items, vendors, customers, batches).
//
//   const picker = new DRP.Lookup({
//       url: DRP.ctx.urls.inv_items,                 // list API that supports ?search=
//       params: () => ({ active: 'true' }),          // extra query parameters, read at search time
//       labelOf: (row) => row.sku + ' - ' + row.name,
//       subOf: (row) => row.category_name,           // optional second line in the list
//       valueOf: (row) => row.id,                    // what .value returns (default: row.id)
//       allowFree: false,                            // true: typed text is accepted as the value
//       onSelect: (row) => {},
//       value: { id: 3, label: 'BOLT - Bolt' },      // initial selection (or a string when allowFree)
//   });
//   container.append(picker.node);
//   picker.value;   // the selected value, or null
//
// Keyboard: arrow keys move, Enter selects, Escape closes. The list is attached to <body> so
// scrolling tables and dialogs never clip it.
DRP.Lookup = class {
    constructor(config) {
        this.cfg = Object.assign({
            params: () => ({}), valueOf: (row) => row.id, subOf: null, allowFree: false, onSelect: null,
            labelOf: (row) => row.name,
        }, config);
        this.selected = null;
        this.results = [];
        this.active = -1;
        this.timer = null;
        this.requestId = 0;

        const listId = 'lk' + Math.random().toString(36).slice(2, 8);
        this.input = DRP.el('input', {
            type: 'text', class: 'form-control', id: this.cfg.id, placeholder: this.cfg.placeholder || 'Type to search',
            autocomplete: 'off', role: 'combobox', 'aria-autocomplete': 'list', 'aria-expanded': 'false',
            'aria-controls': listId, 'aria-label': this.cfg.ariaLabel,
        });
        this.list = DRP.el('ul', { class: 'drp-lookup-list', id: listId, role: 'listbox', hidden: true });
        this.node = DRP.el('div', { class: 'drp-lookup' }, this.input);

        if (this.cfg.value) this.setValue(this.cfg.value);

        this.input.addEventListener('input', () => {
            this.selected = null;
            clearTimeout(this.timer);
            this.timer = setTimeout(() => this.search(), 250);
        });
        this.input.addEventListener('focus', () => this.search());
        this.input.addEventListener('keydown', (e) => this._keydown(e));
        this.input.addEventListener('blur', () => setTimeout(() => {
            this._close();
            if (!this.cfg.allowFree && !this.selected) this.input.value = '';
        }, 150));
        this._reposition = (e) => { if (!e || e.target !== this.list) this._close(); };
    }

    // Call when the picker is removed from the page.
    destroy() {
        this._close();
        this.list.remove();
    }

    get value() {
        if (this.selected) return this.selected.__raw !== undefined ? this.selected.__raw : this.cfg.valueOf(this.selected);
        const text = this.input.value.trim();
        return this.cfg.allowFree && text ? text : null;
    }

    setValue(value) {
        if (typeof value === 'string') {
            // a plain value that is already known (for example a saved batch number)
            this.selected = value && !this.cfg.allowFree ? { __raw: value } : null;
            this.input.value = value;
            return;
        }
        if (value === null || value === undefined) { this.selected = null; this.input.value = ''; return; }
        this.selected = value;
        this.input.value = value.label !== undefined ? value.label : this.cfg.labelOf(value);
    }

    focus() { this.input.focus(); }

    async search() {
        const requestId = ++this.requestId;
        const params = Object.assign({ page_size: 10, search: this.input.value.trim() }, this.cfg.params());
        const [ok, result] = await DRP.request('GET', DRP.url(this.cfg.url, params));
        if (requestId !== this.requestId || document.activeElement !== this.input) return;
        this.results = ok ? result.data.results : [];
        this.active = this.results.length ? 0 : -1;
        this._render();
    }

    _render() {
        this.list.replaceChildren();
        if (!this.results.length) {
            this.list.append(DRP.el('li', { class: 'drp-lookup-empty', text: 'No matches' }));
        } else {
            this.results.forEach((row, index) => {
                const sub = this.cfg.subOf ? this.cfg.subOf(row) : '';
                const option = DRP.el('li', {
                    class: 'drp-lookup-option' + (index === this.active ? ' is-active' : ''),
                    role: 'option', 'aria-selected': index === this.active ? 'true' : 'false', id: this.list.id + '-' + index,
                }, [DRP.el('span', { text: this.cfg.labelOf(row) }), sub ? DRP.el('small', { text: sub }) : null]);
                // mousedown fires before the input's blur, so the choice is not lost
                option.addEventListener('mousedown', (e) => { e.preventDefault(); this._choose(row); });
                this.list.append(option);
            });
        }
        this._open();
    }

    _open() {
        if (!this.list.isConnected) document.body.append(this.list);
        const box = this.input.getBoundingClientRect();
        Object.assign(this.list.style, { left: box.left + 'px', top: box.bottom + 2 + 'px', minWidth: box.width + 'px' });
        this.list.hidden = false;
        this.input.setAttribute('aria-expanded', 'true');
        window.addEventListener('scroll', this._reposition, true);
        window.addEventListener('resize', this._reposition);
    }

    _close() {
        this.list.hidden = true;
        this.input.setAttribute('aria-expanded', 'false');
        this.input.removeAttribute('aria-activedescendant');
        window.removeEventListener('scroll', this._reposition, true);
        window.removeEventListener('resize', this._reposition);
    }

    _choose(row) {
        this.selected = row;
        this.input.value = this.cfg.labelOf(row);
        this._close();
        this.input.classList.remove('is-invalid');
        if (this.cfg.onSelect) this.cfg.onSelect(row);
    }

    _keydown(event) {
        if (this.list.hidden && event.key === 'ArrowDown') { this.search(); return; }
        if (this.list.hidden) return;
        if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
            event.preventDefault();
            const step = event.key === 'ArrowDown' ? 1 : -1;
            this.active = (this.active + step + this.results.length) % Math.max(this.results.length, 1);
            this._render();
            this.input.setAttribute('aria-activedescendant', this.list.id + '-' + this.active);
        } else if (event.key === 'Enter' && this.active >= 0 && this.results[this.active]) {
            event.preventDefault();
            this._choose(this.results[this.active]);
        } else if (event.key === 'Escape') {
            event.stopPropagation();
            this._close();
        }
    }
};
