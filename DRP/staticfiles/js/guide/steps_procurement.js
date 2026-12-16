// Guide steps: Procurement. Vendor, request, approval, quotation, order, order approval, receiving goods and returns.
(function (G) {
    const S = G.S;
    const ch = G.change;
    const needVendor = { ok: function () { return S.s.vendors.length > 0; }, text: 'Add a vendor first.', go: 'proc-vendor' };
    const orderLabel = function (o) { return o.no + ' · ' + G.name('vendors', o.vendor) + ' · ' + S.money(o.total); };
    const itemEg = function () { const items = S.s.items; return items.length ? items[items.length - 1].id : undefined; };

    function orderTable(filter) {
        return G.table('Purchase orders', [G.col('no', 'Number'), G.col('vendor', 'Vendor'), G.col('item', 'Item'), G.col('qty', 'Ordered', 'end'), G.col('got', 'Received', 'end'), G.col('total', 'Total', 'end'), G.col('status', 'Status')],
            S.s.orders.filter(filter || function () { return true; }).slice().reverse().map(function (o) {
                const kind = o.status === 'Received' ? 'success' : o.status === 'Draft' ? '' : 'primary';
                return { no: o.no, vendor: G.name('vendors', o.vendor), item: G.name('items', o.item), qty: S.qty(o.qty), got: S.qty(o.received), total: S.money(o.total), status: G.badge(o.status, kind) };
            }), 'No orders yet.');
    }

    function setOrderStatus(order) {
        order.status = order.received <= 0 ? (order.approved ? 'Approved' : 'Draft') : order.received >= order.qty ? 'Received' : 'Partly received';
    }

    // Shown when there is no Inventory module: the first step lets you add the things you buy.
    const quickItem = {
        id: 'proc-product', title: 'Add what you buy', short: 'A simple item list', perm: 'procurement.vendor.manage', when: function () { return !G.enabled('inventory'); },
        what: 'Your plan has no Inventory module, so items are just names with a price here. Add something you buy so the next steps have something to order.',
        after: ['The item can be chosen on requests, quotations and orders.', 'There is no stock to count, because stock is the Inventory module.'],
        fields: function () { return [{ name: 'name', label: 'Item name', type: 'text', required: true, col: 6, eg: 'Stainless steel sheet' }, { name: 'sku', label: 'Code', type: 'text', required: true, col: 3, eg: 'RM-SS12' }, { name: 'cost', label: 'Usual price', type: 'number', col: 3, eg: 250 }]; },
        action: 'Add item',
        run: function (S2, v) {
            const sku = v.sku.trim().toUpperCase();
            if (S.s.items.some(function (i) { return i.sku === sku; })) throw G.err('The code "' + sku + '" is already used.');
            S.s.items.push({ id: S.id('items'), name: v.name.trim(), sku: sku, category: null, unit: 'pcs', reorder: 0, cost: v.cost || 0, price: 0 });
            return { headline: v.name.trim() + ' added', changes: ['It now appears in the item lists on the next steps.'] };
        },
        records: function () { return G.table('Items', [G.col('sku', 'Code'), G.col('name', 'Item'), G.col('cost', 'Usual price', 'end')], S.s.items.map(function (i) { return { sku: i.sku, name: i.name, cost: S.money(i.cost) }; })); },
    };

    G.addModule({
        key: 'procurement', name: 'Procurement', icon: 'cart', order: 20, story: 'Buy', storyText: 'Request, order and receive from vendors.',
        tagline: 'Buy the right things, from the right vendor, with approval.',
        intro: function () { return 'From a request to goods on the shelf. ' + (G.enabled('inventory') ? 'Receiving goods adds the stock in Inventory automatically.' : 'Your plan has no Inventory module, so receipts are recorded without counting stock.') + (G.enabled('finance') ? ' Receipts also reach your books.' : ''); },
        steps: [
            quickItem,
            {
                id: 'proc-vendor', title: 'Add a vendor', short: 'Who you buy from', perm: 'procurement.vendor.manage', open: { url: '/procurement/vendors/', label: 'Open Vendors' },
                what: 'A vendor is a company you buy from. Keep their contact details and payment terms here once, and every request, quotation and order uses them.',
                after: ['The vendor gets a code such as V-00001 and appears in the Vendors list.', 'It can be chosen on quotations and purchase orders.', 'The payment terms decide when a bill for this vendor falls due.'],
                fields: function () { return [{ name: 'name', label: 'Vendor name', type: 'text', required: true, col: 6, eg: 'Alpha Electro Components' }, { name: 'person', label: 'Contact person', type: 'text', col: 6, eg: 'Srinivas Rao' }, { name: 'phone', label: 'Phone', type: 'text', col: 4, eg: '+91 98250 11223' }, { name: 'email', label: 'Email', type: 'email', col: 5, eg: 'accounts@alpha.example' }, { name: 'terms', label: 'Payment terms (days)', type: 'number', col: 3, eg: 45 }]; },
                action: 'Add vendor',
                run: function (S2, v) {
                    if (S.s.vendors.some(function (x) { return x.name.toLowerCase() === v.name.trim().toLowerCase(); })) throw G.err('A vendor called "' + v.name.trim() + '" already exists.');
                    const before = S.s.vendors.length;
                    const vendor = { id: S.id('vendors'), code: S.number('V'), name: v.name.trim(), person: v.person || '', phone: v.phone || '', email: v.email || '', terms: v.terms || 30 };
                    S.s.vendors.push(vendor);
                    return { headline: vendor.name + ' added as ' + vendor.code, changes: [ch('Vendors', before, before + 1), 'Bills for ' + vendor.name + ' will fall due ' + vendor.terms + ' days after the bill date.'] };
                },
                records: function () { return G.table('Vendors', [G.col('code', 'Code'), G.col('name', 'Vendor'), G.col('person', 'Contact'), G.col('phone', 'Phone'), G.col('terms', 'Terms', 'end')], S.s.vendors.map(function (x) { return { code: x.code, name: x.name, person: x.person, phone: x.phone, terms: x.terms + ' days' }; })); },
            },
            {
                id: 'proc-request', title: 'Raise a purchase request', short: 'Ask for something to be bought', perm: 'procurement.request.manage', open: { url: '/procurement/requests/', label: 'Open Purchase requests' }, needs: function () { return [G.needItems()]; },
                what: 'A request is how anyone in the company says "we need this". It carries what, how many and by when, and it waits for someone with the right to approve it before any money is committed.',
                after: ['A request such as PR-2026-00001 is created in the status Waiting for approval.', 'It appears in the approver\'s list and counts towards the "waiting for approval" alert on their dashboard.', 'Nothing is ordered yet and stock does not change.'],
                fields: function () { return [{ name: 'item', label: 'Item needed', type: 'select', required: true, col: 6, options: S.itemOpts(), eg: itemEg }, { name: 'qty', label: 'Quantity', type: 'number', required: true, col: 3, eg: 200 }, { name: 'needBy', label: 'Needed by', type: 'date', col: 3, eg: function () { return S.today(14); } }, { name: 'purpose', label: 'What for', type: 'text', col: 12, eg: 'Stock for next month\'s production' }]; },
                action: 'Send the request',
                run: function (S2, v) {
                    if (!(v.qty > 0)) throw G.err('The quantity must be more than zero.');
                    const waiting = S.s.requests.filter(function (r) { return r.status === 'Waiting for approval'; }).length;
                    const request = { id: S.id('requests'), no: S.number('PR'), item: v.item, qty: v.qty, needBy: v.needBy, purpose: v.purpose || '', status: 'Waiting for approval' };
                    S.s.requests.push(request);
                    return { headline: request.no + ' is waiting for approval', changes: [ch('Status', 'New', request.status), ch('Requests waiting for approval', waiting, waiting + 1)] };
                },
                records: function () { return G.table('Purchase requests', [G.col('no', 'Number'), G.col('item', 'Item'), G.col('qty', 'Quantity', 'end'), G.col('by', 'Needed by'), G.col('status', 'Status')], S.s.requests.slice().reverse().map(function (r) { return { no: r.no, item: G.name('items', r.item), qty: S.qty(r.qty), by: S.date(r.needBy), status: G.badge(r.status, r.status === 'Approved' ? 'success' : r.status === 'Rejected' ? 'danger' : 'warning') }; })); },
            },
            {
                id: 'proc-decide', title: 'Approve or reject the request', short: 'The approver decides', perm: 'procurement.request.approve', open: { url: '/procurement/requests/', label: 'Open Purchase requests' },
                needs: [{ ok: function () { return S.s.requests.some(function (r) { return r.status === 'Waiting for approval'; }); }, text: 'There is no request waiting for a decision.', go: 'proc-request' }],
                what: 'Someone with approval rights reads the request and approves or rejects it. A rejection needs a reason, so the requester knows why. People cannot approve their own requests in the real system.',
                after: ['The request moves to Approved or Rejected and the requester is notified.', 'An approved request can be turned into an order.', 'It leaves the "waiting for approval" alert.'],
                fields: function () { return [{ name: 'request', label: 'Request', type: 'select', required: true, col: 6, options: S.opts('requests', function (r) { return r.no + ' · ' + G.name('items', r.item) + ' × ' + S.qty(r.qty); }, function (r) { return r.status === 'Waiting for approval'; }), eg: 'first' }, { name: 'decision', label: 'Decision', type: 'select', required: true, col: 3, options: [{ value: 'Approved', label: 'Approve' }, { value: 'Rejected', label: 'Reject' }], eg: 'Approved' }, { name: 'note', label: 'Note', type: 'text', col: 3, eg: 'Within budget' }]; },
                action: 'Record the decision',
                run: function (S2, v) {
                    if (v.decision === 'Rejected' && !(v.note || '').trim()) throw G.err('Say why you are rejecting the request.');
                    const request = S.find('requests', v.request);
                    request.status = v.decision;
                    return { headline: request.no + ' ' + v.decision.toLowerCase(), changes: [ch('Status', 'Waiting for approval', v.decision), v.decision === 'Approved' ? 'The buyer can now ask vendors for quotations or raise an order.' : 'The requester sees your reason: "' + v.note + '".'] };
                },
                records: function () { return G.table('Purchase requests', [G.col('no', 'Number'), G.col('item', 'Item'), G.col('qty', 'Quantity', 'end'), G.col('status', 'Status')], S.s.requests.slice().reverse().map(function (r) { return { no: r.no, item: G.name('items', r.item), qty: S.qty(r.qty), status: G.badge(r.status, r.status === 'Approved' ? 'success' : r.status === 'Rejected' ? 'danger' : 'warning') }; })); },
            },
            {
                id: 'proc-quote', title: 'Record a vendor quotation', short: 'Compare prices', perm: 'procurement.quotation.manage', open: { url: '/procurement/quotations/', label: 'Open Vendor quotations' }, needs: function () { return [needVendor, G.needItems()]; },
                what: 'Ask vendors for prices and record what they say. Keeping quotations side by side shows who is cheapest, and an accepted quotation can be turned into the order.',
                after: ['The quotation is saved with its total, including tax.', 'If you have quotes for the same item from other vendors, the cheapest is pointed out.', 'Accepting it marks it ready to become a purchase order.'],
                fields: function () { return [{ name: 'vendor', label: 'Vendor', type: 'select', required: true, col: 4, options: S.opts('vendors', function (x) { return x.name; }), eg: 'first' }, { name: 'item', label: 'Item', type: 'select', required: true, col: 5, options: S.itemOpts(), eg: itemEg }, { name: 'qty', label: 'Quantity', type: 'number', required: true, col: 3, eg: 200 }, { name: 'price', label: 'Their unit price', type: 'number', required: true, col: 4, eg: 245 }, { name: 'tax', label: 'Tax', type: 'select', col: 4, options: S.taxOpts(), eg: 4 }, { name: 'accept', label: 'Accept this quotation', type: 'checkbox', col: 4, eg: true }]; },
                action: 'Save the quotation',
                run: function (S2, v) {
                    if (!(v.qty > 0) || !(v.price > 0)) throw G.err('Quantity and price must both be more than zero.');
                    const t = G.lineTotals(v.qty, v.price, 0, v.tax);
                    const quote = { id: S.id('vquotes'), no: S.number('VQ'), vendor: v.vendor, item: v.item, qty: v.qty, price: v.price, tax: v.tax, subtotal: t.subtotal, taxAmt: t.tax, total: t.total, status: v.accept ? 'Accepted' : 'Open' };
                    S.s.vquotes.push(quote);
                    const rivals = S.s.vquotes.filter(function (q) { return q.item === v.item && q.id !== quote.id; });
                    const cheapest = rivals.concat([quote]).sort(function (a, b) { return a.price - b.price; })[0];
                    return { headline: quote.no + ' for ' + S.money(t.total) + ' saved', changes: [ch('Subtotal', 0, t.subtotal, 'money'), ch('Tax (' + S.tax(v.tax).name + ')', 0, t.tax, 'money'), ch('Status', 'New', quote.status)],
                        notes: [rivals.length ? (cheapest.id === quote.id ? 'This is the cheapest quote so far for ' + G.name('items', v.item) + '.' : cheapest.no + ' from ' + G.name('vendors', cheapest.vendor) + ' is cheaper at ' + S.money(cheapest.price) + ' a unit.') : 'Add quotes from other vendors for the same item to compare them.'] };
                },
                records: function () { return G.table('Vendor quotations', [G.col('no', 'Number'), G.col('vendor', 'Vendor'), G.col('item', 'Item'), G.col('price', 'Unit price', 'end'), G.col('total', 'Total', 'end'), G.col('status', 'Status')], S.s.vquotes.slice().reverse().map(function (q) { return { no: q.no, vendor: G.name('vendors', q.vendor), item: G.name('items', q.item), price: S.money(q.price), total: S.money(q.total), status: G.badge(q.status, q.status === 'Accepted' ? 'success' : '') }; })); },
            },
            {
                id: 'proc-order', title: 'Create a purchase order', short: 'Commit to a vendor', perm: 'procurement.order.manage', open: { url: '/procurement/orders/', label: 'Open Purchase orders' }, needs: function () { return [needVendor, G.needItems()]; },
                what: 'The purchase order is your formal order to the vendor: item, quantity, price, tax and the date you expect it. It starts as a draft, so you can still change it before anyone commits.',
                after: ['An order such as PO-2026-00001 is created in the status Draft.', 'The total is worked out from quantity, price and tax.', 'If the amount reaches your approval limit, it will need sign-off before it can go out (set in Administration).'],
                fields: function () {
                    const fields = [{ name: 'vendor', label: 'Vendor', type: 'select', required: true, col: 4, options: S.opts('vendors', function (x) { return x.name; }), eg: 'first' }, { name: 'item', label: 'Item', type: 'select', required: true, col: 5, options: S.itemOpts(), eg: itemEg }, { name: 'qty', label: 'Quantity', type: 'number', required: true, col: 3, eg: 600 }, { name: 'price', label: 'Unit price', type: 'number', required: true, col: 3, eg: 250 }, { name: 'tax', label: 'Tax', type: 'select', col: 3, options: S.taxOpts(), eg: 4 }, { name: 'expected', label: 'Expected on', type: 'date', col: 3, eg: function () { return S.today(7); } }];
                    if (G.enabled('inventory')) fields.push({ name: 'wh', label: 'Deliver to', type: 'select', required: true, col: 3, options: S.whOpts(), eg: 'first' });
                    return fields;
                },
                action: 'Create the order',
                run: function (S2, v) {
                    if (!(v.qty > 0) || !(v.price > 0)) throw G.err('Quantity and price must both be more than zero.');
                    if (G.enabled('inventory') && !v.wh) throw G.err('Choose the warehouse the goods will be delivered to.');
                    const t = G.lineTotals(v.qty, v.price, 0, v.tax);
                    const order = { id: S.id('orders'), no: S.number('PO'), vendor: v.vendor, item: v.item, qty: v.qty, price: v.price, tax: v.tax, subtotal: t.subtotal, taxAmt: t.tax, total: t.total, expected: v.expected, wh: v.wh || null, received: 0, status: 'Draft', approved: false };
                    S.s.orders.push(order);
                    const a = S.s.settings.approval;
                    return { headline: order.no + ' created as a draft for ' + S.money(t.total), changes: [ch('Status', 'New', 'Draft'), ch('Subtotal', 0, t.subtotal, 'money'), ch('Tax (' + S.tax(v.tax).name + ')', 0, t.tax, 'money'), ch('Order total', 0, t.total, 'money')],
                        notes: [a.on && t.total >= a.threshold ? 'This is above your approval limit of ' + S.money(a.threshold) + ', so ' + a.approver + ' has to sign it off in the next step.' : null] };
                },
                records: function () { return orderTable(); },
            },
            {
                id: 'proc-approve', title: 'Approve the order', short: 'Sign-off before it goes out', perm: 'procurement.order.approve', open: { url: '/procurement/orders/', label: 'Open Purchase orders' },
                needs: [{ ok: function () { return S.s.orders.some(function (o) { return o.status === 'Draft'; }); }, text: 'There is no draft order to approve.', go: 'proc-order' }],
                what: 'Approving turns a draft into an order the vendor can act on. If you set an approval workflow in Administration, big orders can only be approved by the person it names, so try both to see the difference.',
                after: ['The order moves from Draft to Approved and can now receive goods.', 'With a workflow in place, an order over the limit is refused until the right person approves it.', 'The approver and the time are recorded on the order.'],
                fields: function () {
                    const a = S.s.settings.approval;
                    return [{ name: 'order', label: 'Order', type: 'select', required: true, col: 7, options: S.opts('orders', orderLabel, function (o) { return o.status === 'Draft'; }), eg: 'first' },
                        { name: 'as', label: 'Approve as', type: 'select', required: true, col: 5, options: [{ value: 'Buyer', label: 'You, as the buyer' }, { value: a.approver, label: a.approver }].filter(function (o, i, all) { return all.findIndex(function (x) { return x.value === o.value; }) === i; }), eg: a.approver, help: a.on ? 'Orders of ' + S.money(a.threshold) + ' or more need ' + a.approver + '.' : 'No approval workflow is set, so anyone with the right can approve.' }];
                },
                action: 'Approve the order',
                run: function (S2, v) {
                    const order = S.find('orders', v.order);
                    const a = S.s.settings.approval;
                    if (a.on && order.total >= a.threshold && v.as !== a.approver) throw G.err('The "Purchase orders above ' + S.money(a.threshold) + '" workflow applies, so this needs sign-off from ' + a.approver + ' first. Choose "' + a.approver + '" in Approve as, or change the workflow in Administration.');
                    order.approved = true;
                    order.approvedBy = v.as;
                    setOrderStatus(order);
                    return { headline: order.no + ' approved by ' + v.as, changes: [ch('Status', 'Draft', 'Approved'), 'The order can now be sent to ' + G.name('vendors', order.vendor) + ' and goods can be received against it.'] };
                },
                records: function () { return orderTable(); },
            },
            {
                id: 'proc-receive', title: 'Receive the goods', short: 'A goods receipt (GRN)', perm: 'procurement.receipt.manage', open: { url: '/procurement/receipts/', label: 'Open Goods receipts' },
                needs: [{ ok: function () { return S.s.orders.some(function (o) { return o.approved && o.received < o.qty; }); }, text: 'There is no approved order with goods still to come.', go: 'proc-approve' }],
                what: 'When the goods arrive, record what actually came against the order. You can receive part of an order and the rest later. Receiving is what brings the stock in and creates the entry in your books.',
                after: function () { return ['The order shows how much is received and moves to Partly received or Received.', G.enabled('inventory') ? 'Stock in the chosen warehouse rises by the quantity received, valued at the order price.' : 'No stock is counted, because Inventory is not part of this plan.', G.enabled('finance') ? 'Your books get an entry: Dr Inventory, Cr Goods received not invoiced.' : 'Finance is not part of this plan, so nothing is posted to the books.']; },
                fields: function () {
                    const open = S.s.orders.filter(function (o) { return o.approved && o.received < o.qty; });
                    const fields = [{ name: 'order', label: 'Order', type: 'select', required: true, col: 6, options: open.map(function (o) { return { value: o.id, label: o.no + ' · ' + G.name('items', o.item) + ' · ' + S.qty(o.qty - o.received) + ' still to come' }; }), eg: 'first' }, { name: 'qty', label: 'Quantity received', type: 'number', required: true, col: 3, eg: function () { return open.length ? open[0].qty - open[0].received : 100; } }, { name: 'note', label: 'Delivery note', type: 'text', col: 3, eg: 'DN-48210' }];
                    return fields;
                },
                action: 'Record the receipt',
                run: function (S2, v) {
                    const order = S.find('orders', v.order);
                    const left = order.qty - order.received;
                    if (!(v.qty > 0)) throw G.err('The quantity must be more than zero.');
                    if (v.qty > left + 1e-9) throw G.err('Only ' + S.qty(left) + ' are still to come on ' + order.no + '. You cannot receive more than was ordered.');
                    const item = S.find('items', order.item);
                    const changes = [];
                    let moved = null;
                    if (G.enabled('inventory')) {
                        moved = S.move({ item: order.item, wh: order.wh, qty: v.qty, unitCost: order.price, kind: 'Goods receipt' });
                        changes.push(ch('Stock of ' + item.name, moved.before.total, moved.after.total, 'qty', item.unit));
                    }
                    const before = order.received;
                    order.received += v.qty;
                    const was = order.status;
                    setOrderStatus(order);
                    const receipt = { id: S.id('receipts'), no: S.number('GRN'), order: order.id, item: order.item, wh: order.wh, qty: v.qty, returned: 0, cost: order.price, note: v.note || '' };
                    S.s.receipts.push(receipt);
                    changes.unshift(ch('Received on ' + order.no, before, order.received, 'qty', item.unit), ch('Order status', was, order.status));
                    const entry = G.enabled('inventory') ? S.post('Goods receipt ' + receipt.no + ' from ' + G.name('vendors', order.vendor), [['1200', v.qty * order.price, 0], ['2100', 0, v.qty * order.price]], 'Procurement') : null;
                    return { headline: receipt.no + ' recorded: ' + S.qty(v.qty) + ' ' + item.unit + ' received', changes: changes, notes: [S.postText(entry)] };
                },
                records: function () { return G.table('Goods receipts', [G.col('no', 'Number'), G.col('order', 'Order'), G.col('item', 'Item'), G.col('qty', 'Quantity', 'end'), G.col('returned', 'Returned', 'end')], S.s.receipts.slice().reverse().map(function (r) { return { no: r.no, order: G.name('orders', r.order, 'no'), item: G.name('items', r.item), qty: S.qty(r.qty), returned: S.qty(r.returned) }; })); },
            },
            {
                id: 'proc-return', title: 'Return faulty goods', short: 'A purchase return', perm: 'procurement.return.manage', open: { url: '/procurement/returns/', label: 'Open Purchase returns' },
                needs: [{ ok: function () { return S.s.receipts.some(function (r) { return r.qty - r.returned > 0; }); }, text: 'There is nothing received to return yet.', go: 'proc-receive' }],
                what: 'If goods are damaged or wrong, send them back against the receipt. The returned quantity comes off the order\'s received total, so the order shows it is still waiting for good stock.',
                after: function () { return ['The order\'s received quantity falls, and its status may go back to Partly received.', G.enabled('inventory') ? 'Stock in that warehouse falls by the quantity returned.' : 'No stock changes, because Inventory is not part of this plan.', G.enabled('finance') ? 'The books reverse that part of the receipt.' : 'Finance is not part of this plan, so nothing is posted.']; },
                fields: function () { return [{ name: 'receipt', label: 'Receipt', type: 'select', required: true, col: 6, options: S.opts('receipts', function (r) { return r.no + ' · ' + G.name('items', r.item) + ' · ' + S.qty(r.qty - r.returned) + ' can be returned'; }, function (r) { return r.qty - r.returned > 0; }), eg: 'last' }, { name: 'qty', label: 'Quantity returned', type: 'number', required: true, col: 3, eg: 5 }, { name: 'reason', label: 'Reason', type: 'text', required: true, col: 3, eg: 'Damaged in transit' }]; },
                action: 'Return the goods',
                run: function (S2, v) {
                    const receipt = S.find('receipts', v.receipt);
                    const order = S.find('orders', receipt.order);
                    const item = S.find('items', receipt.item);
                    const room = receipt.qty - receipt.returned;
                    if (!(v.qty > 0) || v.qty > room + 1e-9) throw G.err('You can return between 0 and ' + S.qty(room) + ' from ' + receipt.no + '.');
                    const changes = [];
                    if (G.enabled('inventory')) {
                        const moved = S.move({ item: receipt.item, wh: receipt.wh, qty: -v.qty, kind: 'Purchase return' });
                        changes.push(ch('Stock of ' + item.name, moved.before.total, moved.after.total, 'qty', item.unit));
                    }
                    const before = order.received;
                    const was = order.status;
                    receipt.returned += v.qty;
                    order.received -= v.qty;
                    setOrderStatus(order);
                    changes.unshift(ch('Received on ' + order.no, before, order.received, 'qty', item.unit), ch('Order status', was, order.status));
                    const entry = G.enabled('inventory') ? S.post('Purchase return against ' + receipt.no, [['2100', v.qty * receipt.cost, 0], ['1200', 0, v.qty * receipt.cost]], 'Procurement') : null;
                    S.s.preturns.push({ id: S.id('preturns'), no: S.number('PRT'), receipt: receipt.id, qty: v.qty, reason: v.reason });
                    return { headline: S.qty(v.qty) + ' ' + item.unit + ' returned to ' + G.name('vendors', order.vendor), changes: changes, notes: [S.postText(entry)] };
                },
                records: function () { return orderTable(function (o) { return o.approved; }); },
            },
        ],
    });
})(window.DRPGuide);
