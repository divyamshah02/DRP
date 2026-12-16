// Guide sandbox: a small pretend company that lives only in this browser tab (sessionStorage).
// Steps in the guide read and change it, so stock added in Inventory can be sold in Sales,
// a purchase order approval follows the workflow set in Administration, and so on.
// Nothing here ever reaches the server. "Clear sandbox" wipes it.
window.DRPGuide = window.DRPGuide || { modules: [] };

(function (G) {
    const KEY = 'drp-guide-sandbox-v1';
    const YEAR = new Date().getFullYear();
    const LOCALES = { '₹': 'en-IN', '$': 'en-US', '€': 'de-DE', '£': 'en-GB' };
    const NO_YEAR = ['V', 'C', 'EMP', 'BOM', 'TSK'];
    const PREFIXES = { PR: 'PR', VQ: 'VQ', PO: 'PO', GRN: 'GRN', PRT: 'PRT', SQ: 'QT', SO: 'SO', DC: 'DC', INV: 'INV', SRT: 'SR', CN: 'CN', BOM: 'BOM', WO: 'WO', EMP: 'E', PAY: 'PAY', JV: 'JV', BILL: 'BILL', SE: 'SE', V: 'V', C: 'C', TSK: 'TSK' };

    G.registry = [];
    G.addModule = function (definition) { G.registry.push(definition); };

    G.err = function (message) { return Object.assign(new Error(message), { guide: true }); };

    function accounts() {
        return [['1000', 'Cash', 'asset'], ['1010', 'Bank', 'asset'], ['1100', 'Accounts receivable', 'asset'], ['1200', 'Inventory', 'asset'], ['1210', 'Work in progress', 'asset'],
            ['1300', 'Input tax recoverable', 'asset'], ['2000', 'Accounts payable', 'liability'], ['2100', 'Goods received not invoiced', 'liability'], ['2200', 'Salaries payable', 'liability'], ['2210', 'Payroll deductions payable', 'liability'],
            ['2300', 'Sales tax payable', 'liability'], ['3000', "Owner's equity", 'equity'], ['4000', 'Sales revenue', 'income'], ['4100', 'Sales returns and allowances', 'income'],
            ['5000', 'Cost of goods sold', 'expense'], ['6000', 'General expenses', 'expense'], ['6100', 'Salaries and wages', 'expense'], ['6200', 'Rent and utilities', 'expense'],
        ].map(function (a) { return { code: a[0], name: a[1], type: a[2] }; });
    }

    function blank() {
        return {
            v: 1, seq: {}, done: {},
            settings: { company: '', currency: '₹', timezone: 'Asia/Kolkata', dateFormat: 'DD/MM/YYYY', numbering: {}, approval: { on: false, threshold: 100000, approver: 'Director' }, brand: { color: '' } },
            taxes: [{ id: 1, name: 'No tax', rate: 0 }, { id: 2, name: 'GST 5%', rate: 5 }, { id: 3, name: 'GST 12%', rate: 12 }, { id: 4, name: 'GST 18%', rate: 18 }],
            branches: [{ id: 1, name: 'Head office', city: '' }], roles: [], users: [], tasks: [],
            categories: [], items: [], warehouses: [], stock: {}, ledger: [],
            vendors: [], requests: [], vquotes: [], orders: [], receipts: [], preturns: [],
            customers: [], squotes: [], sorders: [], deliveries: [], invoices: [], payments: [], sreturns: [],
            boms: [], workorders: [],
            departments: [], employees: [], attendance: [], leaves: [], payroll: [],
            accounts: accounts(), journal: [], bills: [], billpay: [],
            activity: [],
        };
    }

    const S = G.S = { s: null };

    S.load = function () {
        try {
            const raw = window.sessionStorage.getItem(KEY);
            const parsed = raw ? JSON.parse(raw) : null;
            S.s = parsed && parsed.v === 1 ? parsed : blank();
        } catch (e) { S.s = blank(); }
        if (!S.s.journal.length) S.openBooks();
    };
    S.save = function () { try { window.sessionStorage.setItem(KEY, JSON.stringify(S.s)); } catch (e) { /* storage full or blocked: the sandbox still works until the tab closes */ } };
    S.reset = function () {
        try { window.sessionStorage.removeItem(KEY); } catch (e) { /* nothing to remove */ }
        S.s = blank();
        S.openBooks();
        S.save();
    };
    S.openBooks = function () {
        S.s.journal.push({ id: 1, no: 'JV-' + YEAR + '-00001', date: S.today(), memo: 'Opening capital', src: 'Opening', lines: [{ code: '1010', dr: 1000000, cr: 0 }, { code: '3000', dr: 0, cr: 1000000 }] });
        S.s.seq.JV = 1;
    };

    // ---- Small helpers -------------------------------------------------------------
    S.today = function (offsetDays) {
        const d = new Date();
        d.setDate(d.getDate() + (offsetDays || 0));
        return d.getFullYear() + '-' + String(d.getMonth() + 1).padStart(2, '0') + '-' + String(d.getDate()).padStart(2, '0');
    };
    S.id = function (collection) { const rows = S.s[collection]; return rows.length ? Math.max.apply(null, rows.map(function (r) { return r.id; })) + 1 : 1; };
    S.find = function (collection, id) { return S.s[collection].find(function (r) { return String(r.id) === String(id); }); };
    S.has = function (module) { return G.enabled(module); };
    S.qty = function (n) { return String(Math.round(Number(n) * 1000) / 1000); };
    S.money = function (n, decimals) {
        const symbol = S.s.settings.currency;
        const places = decimals === undefined ? 2 : decimals;
        const text = new Intl.NumberFormat(LOCALES[symbol] || 'en-IN', { minimumFractionDigits: places, maximumFractionDigits: places }).format(Math.abs(Number(n) || 0));
        return (n < 0 ? '-' : '') + symbol + text;
    };
    S.date = function (iso) {
        if (!iso) return '';
        const p = iso.split('-');
        return S.s.settings.dateFormat === 'MM/DD/YYYY' ? p[1] + '/' + p[2] + '/' + p[0] : S.s.settings.dateFormat === 'YYYY-MM-DD' ? iso : p[2] + '/' + p[1] + '/' + p[0];
    };

    S.number = function (kind) {
        S.s.seq[kind] = (S.s.seq[kind] || 0) + 1;
        const custom = S.s.settings.numbering[kind] || {};
        const prefix = custom.prefix || PREFIXES[kind] || kind;
        const digits = custom.digits || 5;
        const withYear = custom.year === undefined ? !NO_YEAR.includes(kind) : custom.year;
        return prefix + '-' + (withYear ? YEAR + '-' : '') + String(S.s.seq[kind]).padStart(digits, '0');
    };
    S.previewNumber = function (kind, custom) {
        const prefix = custom.prefix || PREFIXES[kind] || kind;
        return prefix + '-' + (custom.year ? YEAR + '-' : '') + String(((S.s.seq[kind] || 0) + 1)).padStart(custom.digits || 5, '0');
    };

    S.log = function (action, detail) {
        S.s.activity.unshift({ t: new Date().toISOString(), who: 'You', action: action, detail: detail });
        if (S.s.activity.length > 200) S.s.activity.length = 200;
    };

    S.tax = function (id) { return S.s.taxes.find(function (t) { return String(t.id) === String(id); }) || { name: 'No tax', rate: 0 }; };

    // ---- Select options for forms ----------------------------------------------------
    S.opts = function (collection, label, filter) {
        return S.s[collection].filter(filter || function () { return true; }).map(function (r) { return { value: r.id, label: label(r) }; });
    };
    S.itemOpts = function (filter) { return S.opts('items', function (i) { return i.name + ' (' + i.sku + ')'; }, filter); };
    S.whOpts = function () { return S.opts('warehouses', function (w) { return w.name; }); };
    S.taxOpts = function () { return S.opts('taxes', function (t) { return t.name; }); };

    // ---- Stock ---------------------------------------------------------------------------
    function bucket(wh, item) { S.s.stock[wh] = S.s.stock[wh] || {}; S.s.stock[wh][item] = S.s.stock[wh][item] || { qty: 0, value: 0 }; return S.s.stock[wh][item]; }
    S.onHand = function (item, wh) {
        let total = 0;
        Object.keys(S.s.stock).forEach(function (w) { if (wh === undefined || wh === null || String(w) === String(wh)) total += ((S.s.stock[w] || {})[item] || { qty: 0 }).qty; });
        return total;
    };
    S.stockValue = function (item, wh) {
        let total = 0;
        Object.keys(S.s.stock).forEach(function (w) { if (wh === undefined || wh === null || String(w) === String(wh)) total += ((S.s.stock[w] || {})[item] || { value: 0 }).value; });
        return total;
    };
    S.avgCost = function (item) {
        const qty = S.onHand(item);
        const record = S.find('items', item);
        return qty > 0 ? S.stockValue(item) / qty : (record ? record.cost || 0 : 0);
    };

    // Moves stock in (qty > 0) or out (qty < 0). Refuses to go below zero, like the real system.
    S.move = function (o) {
        const item = S.find('items', o.item);
        const wh = S.find('warehouses', o.wh);
        const cell = bucket(o.wh, o.item);
        const before = { qty: cell.qty, value: cell.value, total: S.onHand(o.item), totalValue: S.stockValue(o.item) };
        if (o.qty < 0 && cell.qty + o.qty < -1e-9) {
            throw G.err('Not enough stock of ' + item.name + ' in ' + wh.name + '. Available: ' + S.qty(cell.qty) + ' ' + item.unit + '.');
        }
        let cost;
        if (o.qty > 0) {
            cost = o.unitCost === undefined || o.unitCost === null ? S.avgCost(o.item) : o.unitCost;
            cell.qty += o.qty;
            cell.value += o.qty * cost;
        } else {
            cost = cell.qty > 0 ? cell.value / cell.qty : item.cost || 0;
            cell.qty += o.qty;
            cell.value = cell.qty <= 1e-9 ? 0 : cell.value + o.qty * cost;
        }
        const row = { id: S.id('ledger'), no: S.number('SE'), date: S.today(), kind: o.kind, item: o.item, wh: o.wh, qty: o.qty, cost: cost, balance: cell.qty, ref: o.ref || '', note: o.note || '' };
        S.s.ledger.unshift(row);
        return { row: row, cost: cost, value: Math.abs(o.qty) * cost, before: before, after: { qty: cell.qty, value: cell.value, total: S.onHand(o.item), totalValue: S.stockValue(o.item) } };
    };

    // ---- Books ---------------------------------------------------------------------------------
    // Posts a balanced entry when Finance is switched on. Returns the entry, or null when there are no books.
    S.post = function (memo, lines, src) {
        if (!S.has('finance')) return null;
        const clean = lines.filter(function (l) { return (l[1] || 0) > 0.0049 || (l[2] || 0) > 0.0049; }).map(function (l) { return { code: l[0], dr: Math.round((l[1] || 0) * 100) / 100, cr: Math.round((l[2] || 0) * 100) / 100 }; });
        if (!clean.length) return null;
        const dr = clean.reduce(function (t, l) { return t + l.dr; }, 0);
        const cr = clean.reduce(function (t, l) { return t + l.cr; }, 0);
        if (Math.abs(dr - cr) > 0.02) throw G.err('That entry does not balance: debits ' + S.money(dr) + ' and credits ' + S.money(cr) + '.');
        const entry = { id: S.id('journal'), no: S.number('JV'), date: S.today(), memo: memo, src: src || 'Manual', lines: clean };
        S.s.journal.push(entry);
        return entry;
    };
    S.postText = function (entry) {
        if (!entry) return S.has('finance') ? null : 'Finance & Accounts is not part of this plan, so nothing is posted to the books.';
        return 'Books: ' + entry.no + ' posted. ' + entry.lines.map(function (l) { return (l.dr ? 'Dr ' : 'Cr ') + S.accountName(l.code) + ' ' + S.money(l.dr || l.cr); }).join(', ') + '.';
    };
    S.accountName = function (code) { const a = S.s.accounts.find(function (x) { return x.code === code; }); return a ? a.name : code; };
    S.trial = function () {
        const totals = {};
        S.s.journal.forEach(function (j) { j.lines.forEach(function (l) { totals[l.code] = totals[l.code] || { dr: 0, cr: 0 }; totals[l.code].dr += l.dr; totals[l.code].cr += l.cr; }); });
        return S.s.accounts.map(function (a) { const t = totals[a.code] || { dr: 0, cr: 0 }; return { code: a.code, name: a.name, type: a.type, dr: t.dr, cr: t.cr, net: t.dr - t.cr }; });
    };

    // ---- Sample data -----------------------------------------------------------------------------
    S.seedSample = function () {
        const s = S.s;
        const add = function (collection, row) { row.id = S.id(collection); s[collection].push(row); return row; };
        if (!s.categories.length) {
            const raw = add('categories', { name: 'Raw material', note: 'Bought in, used in production' });
            const fin = add('categories', { name: 'Finished goods', note: 'Made here and sold' });
            [['Stainless steel sheet 1.2 mm', 'RM-SS12', raw, 'kg', 120, 250, 0], ['BLDC motor 10,000 rpm', 'RM-MOT', raw, 'pcs', 20, 4300, 0], ['Controller PCB', 'RM-PCB', raw, 'pcs', 30, 520, 0],
                ['Digital pH meter', 'FG-PH100', fin, 'pcs', 10, 3100, 7800], ['Magnetic stirrer with hot plate', 'FG-MS200', fin, 'pcs', 8, 4200, 9900]].forEach(function (r) {
                add('items', { name: r[0], sku: r[1], category: r[2].id, unit: r[3], reorder: r[4], cost: r[5], price: r[6] });
            });
        }
        if (!s.warehouses.length) { add('warehouses', { name: 'Raw Material Store', code: 'RM' }); add('warehouses', { name: 'Finished Goods Store', code: 'FG' }); }
        if (!s.vendors.length) {
            add('vendors', { code: S.number('V'), name: 'Alpha Electro Components', person: 'Srinivas Rao', phone: '+91 98250 11223', email: 'accounts@alpha.example', terms: 45 });
            add('vendors', { code: S.number('V'), name: 'Shree Ganesh Steel Traders', person: 'Mukesh Patel', phone: '+91 98250 33445', email: 'sales@sgst.example', terms: 30 });
        }
        if (!s.customers.length) {
            add('customers', { code: S.number('C'), name: 'LabMart India', person: 'Anita Shah', phone: '+91 99090 55667', email: 'buy@labmart.example', terms: 30 });
            add('customers', { code: S.number('C'), name: 'Navkar Pharma Labs', person: 'Dr. Jain', phone: '+91 99090 77889', email: 'purchase@navkar.example', terms: 15 });
        }
        if (!s.departments.length) { add('departments', { name: 'Production' }); add('departments', { name: 'Sales' }); add('departments', { name: 'Accounts' }); }
        if (!s.employees.length) {
            [['Vikram Patel', 'Production Manager', 1, 62000, -420], ['Nisha Desai', 'Sales Manager', 2, 54000, -300], ['Mehul Parikh', 'Accountant', 3, 46000, -260], ['Jignesh Solanki', 'Machine Operator', 1, 28000, -200]].forEach(function (r) {
                add('employees', { code: S.number('EMP'), name: r[0], designation: r[1], department: r[2], salary: r[3], joined: S.today(r[4]) });
            });
        }
        S.log('Sample data', 'Loaded sample items, warehouses, vendors, customers, departments and employees');
        S.save();
    };

    // ---- Helpers the step files share ---------------------------------------------------------
    G.change = function (label, from, to, fmt, unit) { return { label: label, from: from, to: to, fmt: fmt, unit: unit }; };
    G.table = function (title, columns, rows, empty, limit) {
        return { title: title, columns: columns.map(function (c) { return typeof c === 'string' ? { key: c.toLowerCase().replace(/[^a-z0-9]+/g, '_'), label: c } : c; }), rows: rows, empty: empty, limit: limit };
    };
    G.col = function (key, label, align) { return { key: key, label: label, align: align }; };
    G.name = function (collection, id, field) { const row = S.find(collection, id); return row ? row[field || 'name'] : ''; };
    G.unit = function (itemId) { const i = S.find('items', itemId); return i ? i.unit : ''; };
    G.lineTotals = function (qty, price, discountPercent, taxId) {
        const subtotal = Math.round(qty * price * (1 - (discountPercent || 0) / 100) * 100) / 100;
        const tax = Math.round(subtotal * S.tax(taxId).rate) / 100;
        return { subtotal: subtotal, tax: tax, total: Math.round((subtotal + tax) * 100) / 100 };
    };
    G.balance = function (invoice) { return Math.max(0, Math.round((invoice.total - invoice.paid - invoice.credited) * 100) / 100); };
    G.needItems = function () {
        return { ok: function () { return S.s.items.length > 0; }, text: 'You need at least one item. ' + (G.enabled('inventory') ? 'Add one in Inventory, or load sample data.' : 'Add one in the first step, or load sample data.'), go: G.enabled('inventory') ? 'inv-item' : null, module: 'inventory' };
    };
    G.workingDays = function (from, to) {
        let count = 0;
        const cursor = new Date(from + 'T12:00:00');
        const end = new Date(to + 'T12:00:00');
        while (cursor <= end) { const day = cursor.getDay(); if (day !== 0 && day !== 6) count += 1; cursor.setDate(cursor.getDate() + 1); }
        return count;
    };
    G.badge = function (text, kind) { return { text: text, kind: kind }; };

    // The brand colour the guide previews is put back when the sandbox is cleared.
    S.applyBrand = function () {
        const color = S.s.settings.brand.color;
        if (color && typeof drpSetBrand === 'function') drpSetBrand(color, null);
    };
})(window.DRPGuide);
