// Guide steps: Inventory. Category, item, warehouse, then stock moving in, out, between places and being corrected.
(function (G) {
    const S = G.S;
    const ch = G.change;
    const UNITS = ['pcs', 'kg', 'ltr', 'box', 'set', 'm'].map(function (u) { return { value: u, label: u }; });
    const needItem = { ok: function () { return S.s.items.length > 0; }, text: 'Add at least one item.', go: 'inv-item' };
    const needWarehouse = { ok: function () { return S.s.warehouses.length > 0; }, text: 'Add a warehouse to keep the stock in.', go: 'inv-warehouse' };

    function ledgerTable(limit) {
        return G.table('Stock ledger, newest first', [G.col('no', 'Entry'), G.col('date', 'Date'), G.col('item', 'Item'), G.col('wh', 'Warehouse'), G.col('type', 'Type'), G.col('qty', 'Quantity', 'end'), G.col('bal', 'Balance there', 'end')],
            S.s.ledger.map(function (l) {
                return { no: l.no, date: S.date(l.date), item: G.name('items', l.item), wh: G.name('warehouses', l.wh), type: l.kind, qty: (l.qty > 0 ? '+' : '') + S.qty(l.qty), bal: S.qty(l.balance) };
            }), 'No stock has moved yet.', limit || 8);
    }

    function stockTable() {
        return G.table('Stock by item', [G.col('sku', 'SKU'), G.col('name', 'Item'), G.col('qty', 'On hand', 'end'), G.col('reorder', 'Reorder at', 'end'), G.col('status', 'Status'), G.col('value', 'Value', 'end')],
            S.s.items.map(function (i) {
                const on = S.onHand(i.id);
                const low = i.reorder > 0 && on <= i.reorder;
                return { sku: i.sku, name: i.name, qty: S.qty(on) + ' ' + i.unit, reorder: i.reorder ? S.qty(i.reorder) : '-', status: G.badge(low ? 'Low stock' : 'OK', low ? 'warning' : 'success'), value: S.money(S.stockValue(i.id)) };
            }), 'No items yet. Add an item first.');
    }

    function stockNotes(item, result) {
        const low = item.reorder > 0 && result.after.total <= item.reorder;
        const wasLow = item.reorder > 0 && result.before.total <= item.reorder;
        if (low) return item.name + ' is now at or below its reorder level (' + S.qty(item.reorder) + '). The dashboard and the stock report flag it as Low stock.';
        if (wasLow) return item.name + ' is above its reorder level again, so the Low stock alert clears.';
        return null;
    }

    function stockChanges(item, wh, result) {
        return [
            ch('On hand in ' + wh.name, result.before.qty, result.after.qty, 'qty', item.unit),
            ch('On hand in all warehouses', result.before.total, result.after.total, 'qty', item.unit),
            ch('Stock value of ' + item.name, result.before.totalValue, result.after.totalValue, 'money'),
        ];
    }

    G.addModule({
        key: 'inventory', name: 'Inventory', icon: 'box', order: 10, story: 'Stock', storyText: 'Know what you have and where it is.',
        tagline: 'Know what you have, where it is and how it moves.',
        intro: 'Set up what you stock and where it lives, then record every movement. The stock report always agrees with the ledger, because it is built from it.',
        steps: [
            {
                id: 'inv-category', title: 'Add a category', short: 'Group similar items', perm: 'inventory.item.manage', open: { url: '/inventory/categories/', label: 'Open Categories' },
                what: 'Categories group items that belong together, such as raw material or finished goods. They are optional, but they make the item list and the stock report much easier to read.',
                after: ['The category appears in the Categories list.', 'It can be chosen when you add an item, and used to filter the stock report.', 'No stock changes yet: a category only organises things.'],
                fields: function () { return [{ name: 'name', label: 'Category name', type: 'text', required: true, col: 6, eg: 'Raw material' }, { name: 'note', label: 'What belongs here', type: 'text', col: 6, eg: 'Bought in and used in production' }]; },
                action: 'Add category',
                run: function (S2, v) {
                    if (S.s.categories.some(function (c) { return c.name.toLowerCase() === v.name.trim().toLowerCase(); })) throw G.err('A category called "' + v.name.trim() + '" already exists.');
                    const before = S.s.categories.length;
                    S.s.categories.push({ id: S.id('categories'), name: v.name.trim(), note: v.note || '' });
                    return { headline: 'Category "' + v.name.trim() + '" added', changes: ['"' + v.name.trim() + '" now appears when you add or filter items.', ch('Categories', before, before + 1)] };
                },
                records: function () { return G.table('Categories', [G.col('name', 'Category'), G.col('note', 'What belongs here'), G.col('count', 'Items', 'end')], S.s.categories.map(function (c) { return { name: c.name, note: c.note, count: S.s.items.filter(function (i) { return i.category === c.id; }).length }; })); },
            },
            {
                id: 'inv-item', title: 'Add an item', short: 'What you buy, make or sell', perm: 'inventory.item.manage', open: { url: '/inventory/items/', label: 'Open Items' },
                what: 'An item is anything you keep in stock. Give it a unique SKU, a unit, a reorder level and its cost and selling price. Cost is what stock is valued at until you buy more at a different price.',
                after: ['The item appears in the Items list with nothing on hand yet.', 'It can now be chosen on stock entries, purchase orders, quotations and bills of materials.', 'Once stock falls to the reorder level, it is flagged as Low stock.'],
                fields: function () {
                    return [
                        { name: 'name', label: 'Item name', type: 'text', required: true, col: 6, eg: 'Digital pH meter' }, { name: 'sku', label: 'SKU (unique code)', type: 'text', required: true, col: 3, eg: 'FG-PH100' },
                        { name: 'category', label: 'Category', type: 'select', col: 3, options: S.opts('categories', function (c) { return c.name; }), eg: 'last' },
                        { name: 'unit', label: 'Unit', type: 'select', required: true, col: 3, options: UNITS, eg: 'pcs', value: 'pcs' },
                        { name: 'reorder', label: 'Reorder level', type: 'number', col: 3, eg: 10, help: 'Flagged as Low stock at or below this.' },
                        { name: 'cost', label: 'Cost per unit', type: 'number', col: 3, eg: 3100 }, { name: 'price', label: 'Selling price', type: 'number', col: 3, eg: 7800 },
                    ];
                },
                action: 'Add item',
                run: function (S2, v) {
                    const sku = v.sku.trim().toUpperCase();
                    const clash = S.s.items.find(function (i) { return i.sku === sku; });
                    if (clash) throw G.err('The SKU "' + sku + '" is already used by ' + clash.name + '. Each item needs its own code.');
                    const before = S.s.items.length;
                    const item = { id: S.id('items'), name: v.name.trim(), sku: sku, category: v.category, unit: v.unit, reorder: v.reorder || 0, cost: v.cost || 0, price: v.price || 0 };
                    S.s.items.push(item);
                    return { headline: item.name + ' added', changes: [ch('Items', before, before + 1), ch('On hand', 0, 0, 'qty', item.unit), 'Stock is valued at ' + S.money(item.cost) + ' a ' + item.unit + ' until you receive some at another price.'],
                        notes: [S.s.warehouses.length ? null : 'There is no warehouse yet. Add one next, then bring stock in.'] };
                },
                records: function () { return G.table('Items', [G.col('sku', 'SKU'), G.col('name', 'Item'), G.col('cat', 'Category'), G.col('unit', 'Unit'), G.col('reorder', 'Reorder at', 'end'), G.col('qty', 'On hand', 'end')], S.s.items.map(function (i) { return { sku: i.sku, name: i.name, cat: G.name('categories', i.category), unit: i.unit, reorder: i.reorder || '-', qty: S.qty(S.onHand(i.id)) }; })); },
            },
            {
                id: 'inv-warehouse', title: 'Add a warehouse', short: 'Where stock is kept', perm: 'inventory.warehouse.manage', open: { url: '/inventory/warehouses/', label: 'Open Warehouses' },
                what: 'A warehouse is any place you keep stock: a store room, a shop floor, a second site. Stock is always counted per warehouse, and the total is the sum of all of them.',
                after: ['The warehouse appears in the Warehouses list.', 'It can be chosen on inward and outward entries, transfers, receipts and deliveries.', 'Its stock starts at zero.'],
                fields: function () { return [{ name: 'name', label: 'Warehouse name', type: 'text', required: true, col: 6, eg: 'Raw Material Store' }, { name: 'code', label: 'Short code', type: 'text', required: true, col: 3, eg: 'RM' }, { name: 'branch', label: 'Branch', type: 'select', col: 3, options: S.opts('branches', function (b) { return b.name; }), eg: 'first' }]; },
                action: 'Add warehouse',
                run: function (S2, v) {
                    const code = v.code.trim().toUpperCase();
                    if (S.s.warehouses.some(function (w) { return w.code === code; })) throw G.err('A warehouse with the code "' + code + '" already exists.');
                    const before = S.s.warehouses.length;
                    S.s.warehouses.push({ id: S.id('warehouses'), name: v.name.trim(), code: code, branch: v.branch });
                    return { headline: v.name.trim() + ' added', changes: [ch('Warehouses', before, before + 1), 'Stock can now be kept in ' + v.name.trim() + '.'] };
                },
                records: function () { return G.table('Warehouses', [G.col('code', 'Code'), G.col('name', 'Warehouse'), G.col('branch', 'Branch'), G.col('units', 'Units held', 'end'), G.col('value', 'Stock value', 'end')], S.s.warehouses.map(function (w) {
                    let units = 0; let value = 0;
                    Object.keys(S.s.stock[w.id] || {}).forEach(function (k) { units += S.s.stock[w.id][k].qty; value += S.s.stock[w.id][k].value; });
                    return { code: w.code, name: w.name, branch: G.name('branches', w.branch), units: S.qty(units), value: S.money(value) };
                })); },
            },
            {
                id: 'inv-inward', title: 'Bring stock in', short: 'An inward entry', perm: 'inventory.entry.post', open: { url: '/inventory/entries/', label: 'Open Stock entries' }, needs: [needItem, needWarehouse],
                what: 'An inward entry adds stock to one warehouse. Use it for opening stock, goods that did not come through a purchase order, or anything found. Receiving against a purchase order does this for you.',
                after: ['On hand rises in the chosen warehouse and in total.', 'Stock value rises by quantity times cost, and the average cost updates.', 'A line is written to the stock ledger, so the movement can always be traced.', 'If the item was low on stock and is now above its reorder level, the alert clears.'],
                fields: function () {
                    return [
                        { name: 'wh', label: 'Into warehouse', type: 'select', required: true, col: 4, options: S.whOpts(), eg: 'first' }, { name: 'item', label: 'Item', type: 'select', required: true, col: 5, options: S.itemOpts(), eg: 'last' },
                        { name: 'qty', label: 'Quantity', type: 'number', required: true, col: 3, eg: 100 },
                        { name: 'cost', label: 'Cost per unit', type: 'number', col: 4, eg: 3100, help: 'Leave empty to use the item cost.' },
                        { name: 'reason', label: 'Why', type: 'select', required: true, col: 4, options: ['Opening stock', 'Purchase without an order', 'Found in a count', 'Returned by a customer'].map(function (r) { return { value: r, label: r }; }), eg: 'Opening stock' },
                    ];
                },
                action: 'Add the stock',
                run: function (S2, v) {
                    if (!(v.qty > 0)) throw G.err('The quantity must be more than zero.');
                    const item = S.find('items', v.item);
                    const wh = S.find('warehouses', v.wh);
                    const result = S.move({ item: v.item, wh: v.wh, qty: v.qty, unitCost: v.cost === null ? item.cost : v.cost, kind: 'Inward · ' + v.reason });
                    return { headline: S.qty(v.qty) + ' ' + item.unit + ' of ' + item.name + ' added to ' + wh.name, changes: stockChanges(item, wh, result).concat([ch('Average cost', result.before.total ? result.before.totalValue / result.before.total : 0, result.after.totalValue / result.after.total, 'money'), 'Ledger entry ' + result.row.no + ' written.']), notes: [stockNotes(item, result)] };
                },
                records: function () { return ledgerTable(); },
            },
            {
                id: 'inv-outward', title: 'Take stock out', short: 'An outward entry', perm: 'inventory.entry.post', open: { url: '/inventory/entries/', label: 'Open Stock entries' }, needs: [needItem, needWarehouse],
                what: 'An outward entry removes stock from a warehouse: material used, damaged, expired or given away. The system never lets a warehouse go below zero, and values what leaves at the current average cost.',
                after: ['On hand falls in that warehouse and in total.', 'Stock value falls by quantity times average cost.', 'A ledger line records who took what, when and why.', 'If the item drops to its reorder level it is flagged as Low stock.'],
                fields: function () {
                    return [
                        { name: 'wh', label: 'From warehouse', type: 'select', required: true, col: 4, options: S.whOpts(), eg: 'first' }, { name: 'item', label: 'Item', type: 'select', required: true, col: 5, options: S.itemOpts(), eg: 'last' },
                        { name: 'qty', label: 'Quantity', type: 'number', required: true, col: 3, eg: 5, help: 'Try more than you have to see the check.' },
                        { name: 'reason', label: 'Why', type: 'select', required: true, col: 4, options: ['Issued to production', 'Damaged', 'Expired', 'Sample given', 'Used internally'].map(function (r) { return { value: r, label: r }; }), eg: 'Damaged' },
                    ];
                },
                action: 'Take the stock out',
                run: function (S2, v) {
                    if (!(v.qty > 0)) throw G.err('The quantity must be more than zero.');
                    const item = S.find('items', v.item);
                    const wh = S.find('warehouses', v.wh);
                    const result = S.move({ item: v.item, wh: v.wh, qty: -v.qty, kind: 'Outward · ' + v.reason });
                    return { headline: S.qty(v.qty) + ' ' + item.unit + ' of ' + item.name + ' taken out of ' + wh.name, changes: stockChanges(item, wh, result).concat(['Valued at the average cost of ' + S.money(result.cost) + ' each.', 'Ledger entry ' + result.row.no + ' written.']), notes: [stockNotes(item, result)] };
                },
                records: function () { return ledgerTable(); },
            },
            {
                id: 'inv-transfer', title: 'Move stock between warehouses', short: 'A transfer', perm: 'inventory.entry.post', open: { url: '/inventory/entries/', label: 'Open Stock entries' },
                needs: [needItem, { ok: function () { return S.s.warehouses.length > 1; }, text: 'A transfer needs two warehouses.', go: 'inv-warehouse' }],
                what: 'A transfer moves stock from one warehouse to another. It leaves one and enters the other in a single entry, so the total never changes and the value moves with the goods.',
                after: ['On hand falls in the source warehouse and rises in the destination by the same amount.', 'Total stock and total stock value stay exactly the same.', 'Two ledger lines are written, one out and one in.'],
                fields: function () {
                    return [
                        { name: 'from', label: 'From warehouse', type: 'select', required: true, col: 4, options: S.whOpts(), eg: 'first' }, { name: 'to', label: 'To warehouse', type: 'select', required: true, col: 4, options: S.whOpts(), eg: 'last' },
                        { name: 'item', label: 'Item', type: 'select', required: true, col: 4, options: S.itemOpts(), eg: 'last' }, { name: 'qty', label: 'Quantity', type: 'number', required: true, col: 4, eg: 10 },
                    ];
                },
                action: 'Transfer the stock',
                run: function (S2, v) {
                    if (String(v.from) === String(v.to)) throw G.err('Choose two different warehouses.');
                    if (!(v.qty > 0)) throw G.err('The quantity must be more than zero.');
                    const item = S.find('items', v.item);
                    const out = S.move({ item: v.item, wh: v.from, qty: -v.qty, kind: 'Transfer out' });
                    const inn = S.move({ item: v.item, wh: v.to, qty: v.qty, unitCost: out.cost, kind: 'Transfer in' });
                    return { headline: S.qty(v.qty) + ' ' + item.unit + ' of ' + item.name + ' moved to ' + G.name('warehouses', v.to),
                        changes: [ch('In ' + G.name('warehouses', v.from), out.before.qty, out.after.qty, 'qty', item.unit), ch('In ' + G.name('warehouses', v.to), inn.before.qty, inn.after.qty, 'qty', item.unit), ch('Total on hand', out.before.total, inn.after.total, 'qty', item.unit), ch('Total stock value', out.before.totalValue, inn.after.totalValue, 'money')] };
                },
                records: function () { return ledgerTable(); },
            },
            {
                id: 'inv-adjust', title: 'Correct stock after a count', short: 'A stock adjustment', perm: 'inventory.entry.post', open: { url: '/inventory/entries/', label: 'Open Stock entries' }, needs: [needItem, needWarehouse],
                what: 'When a physical count disagrees with the system, enter what you counted. The system works out the difference and posts it as an adjustment with your reason, so the correction is visible to auditors.',
                after: ['On hand becomes exactly the counted quantity.', 'The difference is written to the ledger as an adjustment, up or down.', 'Stock value changes by the difference at average cost.'],
                fields: function () {
                    return [
                        { name: 'wh', label: 'Warehouse', type: 'select', required: true, col: 4, options: S.whOpts(), eg: 'first' }, { name: 'item', label: 'Item', type: 'select', required: true, col: 5, options: S.itemOpts(), eg: 'last' },
                        { name: 'counted', label: 'Quantity you counted', type: 'number', required: true, col: 3, eg: 95 },
                        { name: 'reason', label: 'Reason', type: 'select', required: true, col: 6, options: ['Year-end count', 'Cycle count', 'Breakage found', 'Data entry mistake'].map(function (r) { return { value: r, label: r }; }), eg: 'Cycle count' },
                    ];
                },
                action: 'Post the adjustment',
                run: function (S2, v) {
                    if (v.counted < 0) throw G.err('A count cannot be negative.');
                    const item = S.find('items', v.item);
                    const wh = S.find('warehouses', v.wh);
                    const current = S.onHand(v.item, v.wh);
                    const difference = Math.round((v.counted - current) * 1000) / 1000;
                    if (difference === 0) throw G.err('The count matches what the system has (' + S.qty(current) + '), so there is nothing to adjust.');
                    const result = S.move({ item: v.item, wh: v.wh, qty: difference, kind: 'Adjustment · ' + v.reason });
                    return { headline: 'Stock of ' + item.name + ' in ' + wh.name + ' corrected by ' + (difference > 0 ? '+' : '') + S.qty(difference), changes: stockChanges(item, wh, result).concat(['The reason "' + v.reason + '" is saved with the entry.']), notes: [stockNotes(item, result)] };
                },
                records: function () { return ledgerTable(); },
            },
            {
                id: 'inv-report', title: 'See the stock report', short: 'Everything, live', perm: 'inventory.item.view', open: { url: '/inventory/stock/', label: 'Open Stock' },
                what: 'The stock report and the ledger are two views of the same data. The report shows where you stand now; the ledger shows how you got there. Anything below its reorder level is flagged.',
                after: ['Nothing changes here: this is a read-only view of everything you did in the earlier steps.', 'The same figures feed the dashboard Low stock alert and the stock value in Finance.'],
                view: function () { return [stockTable(), ledgerTable(15)]; },
            },
        ],
    });
})(window.DRPGuide);
