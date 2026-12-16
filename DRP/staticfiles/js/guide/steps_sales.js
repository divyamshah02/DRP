// Guide steps: Sales. Customer, quotation, order, delivery, invoice, payment and returns.
(function (G) {
    const S = G.S;
    const ch = G.change;
    const needCustomer = { ok: function () { return S.s.customers.length > 0; }, text: 'Add a customer first.', go: 'sales-customer' };
    const itemEg = function () { const sale = S.s.items.filter(function (i) { return i.price > 0; }); return sale.length ? sale[sale.length - 1].id : (S.s.items.length ? S.s.items[S.s.items.length - 1].id : undefined); };
    const receivables = function () { return S.s.invoices.reduce(function (t, i) { return t + G.balance(i); }, 0); };
    const statusKind = function (s) { return s === 'Paid' || s === 'Delivered' || s === 'Accepted' ? 'success' : s === 'Overdue' ? 'danger' : s === 'Confirmed' || s === 'Part delivered' || s === 'Part paid' || s === 'Sent' ? 'primary' : ''; };

    function refreshOrder(order) {
        order.status = order.delivered <= 0 ? 'Confirmed' : order.delivered >= order.qty ? 'Delivered' : 'Part delivered';
    }
    function refreshInvoice(invoice) {
        const left = G.balance(invoice);
        invoice.status = left <= 0 ? 'Paid' : (invoice.paid + invoice.credited) > 0 ? 'Part paid' : 'Issued';
    }

    function orderTable() {
        return G.table('Sales orders', [G.col('no', 'Number'), G.col('customer', 'Customer'), G.col('item', 'Item'), G.col('qty', 'Ordered', 'end'), G.col('del', 'Delivered', 'end'), G.col('inv', 'Invoiced', 'end'), G.col('status', 'Status')],
            S.s.sorders.slice().reverse().map(function (o) { return { no: o.no, customer: G.name('customers', o.customer), item: G.name('items', o.item), qty: S.qty(o.qty), del: S.qty(o.delivered), inv: S.qty(o.invoiced), status: G.badge(o.status, statusKind(o.status)) }; }), 'No orders yet.');
    }
    function invoiceTable() {
        return G.table('Sales invoices', [G.col('no', 'Number'), G.col('customer', 'Customer'), G.col('due', 'Due'), G.col('total', 'Total', 'end'), G.col('bal', 'Balance due', 'end'), G.col('status', 'Status')],
            S.s.invoices.slice().reverse().map(function (i) { return { no: i.no, customer: G.name('customers', i.customer), due: S.date(i.due), total: S.money(i.total), bal: S.money(G.balance(i)), status: G.badge(i.status, statusKind(i.status)) }; }), 'No invoices yet.');
    }

    const quickItem = {
        id: 'sales-product', title: 'Add what you sell', short: 'A simple product list', perm: 'sales.customer.manage', when: function () { return !G.enabled('inventory'); },
        what: 'Your plan has no Inventory module, so products are just a name and a price here. Add something you sell so quotations have something to list.',
        after: ['The product can be chosen on quotations and orders.', 'There is no stock to check, because stock is the Inventory module.'],
        fields: function () { return [{ name: 'name', label: 'Product name', type: 'text', required: true, col: 6, eg: 'Digital pH meter' }, { name: 'sku', label: 'Code', type: 'text', required: true, col: 3, eg: 'FG-PH100' }, { name: 'price', label: 'Selling price', type: 'number', required: true, col: 3, eg: 7800 }]; },
        action: 'Add product',
        run: function (S2, v) {
            const sku = v.sku.trim().toUpperCase();
            if (S.s.items.some(function (i) { return i.sku === sku; })) throw G.err('The code "' + sku + '" is already used.');
            S.s.items.push({ id: S.id('items'), name: v.name.trim(), sku: sku, category: null, unit: 'pcs', reorder: 0, cost: 0, price: v.price });
            return { headline: v.name.trim() + ' added', changes: ['It now appears in the product lists on the next steps.'] };
        },
        records: function () { return G.table('Products', [G.col('sku', 'Code'), G.col('name', 'Product'), G.col('price', 'Price', 'end')], S.s.items.map(function (i) { return { sku: i.sku, name: i.name, price: S.money(i.price) }; })); },
    };

    G.addModule({
        key: 'sales', name: 'Sales', icon: 'receipt', order: 40, story: 'Sell', storyText: 'Quote, deliver, invoice and get paid.',
        tagline: 'Quote, deliver, invoice and get paid.',
        intro: function () { return 'From the first quotation to cash in the bank. ' + (G.enabled('inventory') ? 'Deliveries take stock out automatically and refuse to ship what you do not have.' : 'Your plan has no Inventory module, so deliveries are recorded without counting stock.') + (G.enabled('finance') ? ' Invoices, deliveries and payments post to your books by themselves.' : ''); },
        steps: [
            quickItem,
            {
                id: 'sales-customer', title: 'Add a customer', short: 'Who you sell to', perm: 'sales.customer.manage', open: { url: '/sales/customers/', label: 'Open Customers' },
                what: 'A customer is a person or company you sell to. Their contact details and payment terms are saved once and used on every quotation, order and invoice.',
                after: ['The customer gets a code such as C-00001 and appears in the Customers list.', 'It can be chosen on quotations, orders and invoices.', 'The payment terms set the due date of every invoice you raise for them.'],
                fields: function () { return [{ name: 'name', label: 'Customer name', type: 'text', required: true, col: 6, eg: 'LabMart India' }, { name: 'person', label: 'Contact person', type: 'text', col: 6, eg: 'Anita Shah' }, { name: 'phone', label: 'Phone', type: 'text', col: 4, eg: '+91 99090 55667' }, { name: 'email', label: 'Email', type: 'email', col: 5, eg: 'buy@labmart.example' }, { name: 'terms', label: 'Payment terms (days)', type: 'number', col: 3, eg: 30 }]; },
                action: 'Add customer',
                run: function (S2, v) {
                    if (S.s.customers.some(function (x) { return x.name.toLowerCase() === v.name.trim().toLowerCase(); })) throw G.err('A customer called "' + v.name.trim() + '" already exists.');
                    const before = S.s.customers.length;
                    const customer = { id: S.id('customers'), code: S.number('C'), name: v.name.trim(), person: v.person || '', phone: v.phone || '', email: v.email || '', terms: v.terms === null ? 30 : v.terms };
                    S.s.customers.push(customer);
                    return { headline: customer.name + ' added as ' + customer.code, changes: [ch('Customers', before, before + 1), 'Invoices for ' + customer.name + ' will be due ' + customer.terms + ' days after the invoice date.'] };
                },
                records: function () { return G.table('Customers', [G.col('code', 'Code'), G.col('name', 'Customer'), G.col('person', 'Contact'), G.col('terms', 'Terms', 'end')], S.s.customers.map(function (x) { return { code: x.code, name: x.name, person: x.person, terms: x.terms + ' days' }; })); },
            },
            {
                id: 'sales-quote', title: 'Send a quotation', short: 'Offer a price', perm: 'sales.quotation.manage', open: { url: '/sales/quotations/', label: 'Open Quotations' }, needs: function () { return [needCustomer, G.needItems()]; },
                what: 'A quotation tells the customer what you will supply and for how much, with any discount and tax. It does not reserve stock or commit anyone. When they say yes, it becomes an order.',
                after: ['A quotation such as QT-2026-00001 is saved with the status Sent.', 'The discount and tax are worked out and shown on the total.', 'Nothing in stock or in the books changes yet.'],
                fields: function () { return [{ name: 'customer', label: 'Customer', type: 'select', required: true, col: 4, options: S.opts('customers', function (c) { return c.name; }), eg: 'first' }, { name: 'item', label: 'Item', type: 'select', required: true, col: 5, options: S.itemOpts(), eg: itemEg }, { name: 'qty', label: 'Quantity', type: 'number', required: true, col: 3, eg: 4 }, { name: 'price', label: 'Unit price', type: 'number', required: true, col: 3, eg: 7800 }, { name: 'discount', label: 'Discount (%)', type: 'number', col: 3, eg: 5 }, { name: 'tax', label: 'Tax', type: 'select', col: 3, options: S.taxOpts(), eg: 4 }, { name: 'valid', label: 'Valid until', type: 'date', col: 3, eg: function () { return S.today(15); } }]; },
                action: 'Send the quotation',
                run: function (S2, v) {
                    if (!(v.qty > 0) || !(v.price > 0)) throw G.err('Quantity and price must both be more than zero.');
                    if (v.discount < 0 || v.discount > 100) throw G.err('The discount must be between 0 and 100.');
                    const t = G.lineTotals(v.qty, v.price, v.discount, v.tax);
                    const quote = { id: S.id('squotes'), no: S.number('SQ'), customer: v.customer, item: v.item, qty: v.qty, price: v.price, discount: v.discount || 0, tax: v.tax, subtotal: t.subtotal, taxAmt: t.tax, total: t.total, valid: v.valid, status: 'Sent' };
                    S.s.squotes.push(quote);
                    return { headline: quote.no + ' sent to ' + G.name('customers', v.customer) + ' for ' + S.money(t.total), changes: [ch('Before discount', 0, v.qty * v.price, 'money'), ch('After ' + (v.discount || 0) + '% discount', 0, t.subtotal, 'money'), ch('Tax (' + S.tax(v.tax).name + ')', 0, t.tax, 'money'), ch('Quotation total', 0, t.total, 'money')] };
                },
                records: function () { return G.table('Quotations', [G.col('no', 'Number'), G.col('customer', 'Customer'), G.col('item', 'Item'), G.col('total', 'Total', 'end'), G.col('status', 'Status')], S.s.squotes.slice().reverse().map(function (q) { return { no: q.no, customer: G.name('customers', q.customer), item: G.name('items', q.item), total: S.money(q.total), status: G.badge(q.status, statusKind(q.status)) }; })); },
            },
            {
                id: 'sales-order', title: 'Turn it into an order', short: 'The customer said yes', perm: 'sales.order.manage', open: { url: '/sales/orders/', label: 'Open Sales orders' },
                needs: [{ ok: function () { return S.s.squotes.some(function (q) { return q.status === 'Sent'; }); }, text: 'There is no sent quotation to accept.', go: 'sales-quote' }],
                what: 'When the customer accepts, convert the quotation into a sales order. The order copies everything from the quotation so nothing is typed twice, and it becomes the document you deliver and invoice against.',
                after: function () { return ['The quotation is marked Accepted and a sales order such as SO-2026-00001 is Confirmed.', G.enabled('inventory') ? 'The system compares the order with stock and tells you if you are short.' : 'There is no stock check, because Inventory is not part of this plan.', 'The order shows delivered and invoiced quantities as you work through the next steps.']; },
                fields: function () { const f = [{ name: 'quote', label: 'Quotation', type: 'select', required: true, col: 6, options: S.opts('squotes', function (q) { return q.no + ' · ' + G.name('customers', q.customer) + ' · ' + S.money(q.total); }, function (q) { return q.status === 'Sent'; }), eg: 'first' }, { name: 'deliver', label: 'Deliver by', type: 'date', col: 3, eg: function () { return S.today(10); } }]; if (G.enabled('inventory')) f.push({ name: 'wh', label: 'Ship from', type: 'select', required: true, col: 3, options: S.whOpts(), eg: 'last' }); return f; },
                action: 'Confirm the order',
                run: function (S2, v) {
                    const quote = S.find('squotes', v.quote);
                    if (quote.valid && quote.valid < S.today()) throw G.err('That quotation expired on ' + S.date(quote.valid) + '. Make a new one first.');
                    if (G.enabled('inventory') && !v.wh) throw G.err('Choose the warehouse the goods will ship from.');
                    quote.status = 'Accepted';
                    const order = { id: S.id('sorders'), no: S.number('SO'), quote: quote.id, customer: quote.customer, item: quote.item, qty: quote.qty, price: quote.price, discount: quote.discount, tax: quote.tax, total: quote.total, deliverBy: v.deliver, wh: v.wh || null, delivered: 0, invoiced: 0, status: 'Confirmed', unitCost: 0 };
                    S.s.sorders.push(order);
                    const have = S.onHand(order.item, order.wh);
                    const item = S.find('items', order.item);
                    return { headline: order.no + ' confirmed for ' + G.name('customers', order.customer), changes: [ch('Quotation ' + quote.no, 'Sent', 'Accepted'), ch('Order', 'New', 'Confirmed')],
                        notes: [G.enabled('inventory') ? (have >= order.qty ? 'You have ' + S.qty(have) + ' ' + item.unit + ' of ' + item.name + ' in stock, enough for this order.' : 'You only have ' + S.qty(have) + ' ' + item.unit + ' of ' + item.name + ' there and the order needs ' + S.qty(order.qty) + '. Bring stock in (or make it) before delivering, or the delivery will be refused.') : null] };
                },
                records: function () { return orderTable(); },
            },
            {
                id: 'sales-deliver', title: 'Deliver the goods', short: 'A delivery challan', perm: 'sales.delivery.manage', open: { url: '/sales/deliveries/', label: 'Open Deliveries' },
                needs: [{ ok: function () { return S.s.sorders.some(function (o) { return o.delivered < o.qty; }); }, text: 'There is no confirmed order waiting to be delivered.', go: 'sales-order' }],
                what: 'A delivery (challan) records the goods leaving. It can be partial. Posting it takes the stock out and, with Finance, books the cost of what you shipped. If there is not enough stock, the system refuses, which is the point.',
                after: function () { return ['The order shows how much is delivered and moves to Part delivered or Delivered.', G.enabled('inventory') ? 'Stock in the warehouse falls by the quantity shipped, valued at average cost.' : 'No stock is counted, because Inventory is not part of this plan.', G.enabled('finance') ? 'Your books record the cost of goods sold: Dr Cost of goods sold, Cr Inventory.' : 'Finance is not part of this plan, so nothing is posted to the books.']; },
                fields: function () { const open = S.s.sorders.filter(function (o) { return o.delivered < o.qty; }); return [{ name: 'order', label: 'Order', type: 'select', required: true, col: 6, options: open.map(function (o) { return { value: o.id, label: o.no + ' · ' + G.name('customers', o.customer) + ' · ' + S.qty(o.qty - o.delivered) + ' left' }; }), eg: 'first' }, { name: 'qty', label: 'Quantity to deliver', type: 'number', required: true, col: 3, eg: function () { return open.length ? open[0].qty - open[0].delivered : 1; } }, { name: 'transport', label: 'Transport', type: 'text', col: 3, eg: 'Truck GJ-01-AB-1234' }]; },
                action: 'Post the delivery',
                run: function (S2, v) {
                    const order = S.find('sorders', v.order);
                    const left = order.qty - order.delivered;
                    if (!(v.qty > 0) || v.qty > left + 1e-9) throw G.err('You can deliver between 0 and ' + S.qty(left) + ' on ' + order.no + '.');
                    const item = S.find('items', order.item);
                    const changes = [];
                    let cost = item.cost || 0;
                    if (G.enabled('inventory')) {
                        const moved = S.move({ item: order.item, wh: order.wh, qty: -v.qty, kind: 'Delivery' });
                        cost = moved.cost;
                        changes.push(ch('Stock of ' + item.name, moved.before.total, moved.after.total, 'qty', item.unit));
                    }
                    const before = order.delivered;
                    const was = order.status;
                    order.delivered += v.qty;
                    order.unitCost = cost;
                    refreshOrder(order);
                    const delivery = { id: S.id('deliveries'), no: S.number('DC'), order: order.id, qty: v.qty, cost: cost, transport: v.transport || '' };
                    S.s.deliveries.push(delivery);
                    changes.unshift(ch('Delivered on ' + order.no, before, order.delivered, 'qty', item.unit), ch('Order status', was, order.status));
                    const entry = G.enabled('inventory') ? S.post('Delivery ' + delivery.no + ' to ' + G.name('customers', order.customer), [['5000', v.qty * cost, 0], ['1200', 0, v.qty * cost]], 'Sales') : null;
                    return { headline: delivery.no + ': ' + S.qty(v.qty) + ' ' + item.unit + ' delivered', changes: changes, notes: [S.postText(entry)] };
                },
                records: function () { return orderTable(); },
            },
            {
                id: 'sales-invoice', title: 'Raise the invoice', short: 'Ask to be paid', perm: 'sales.invoice.manage', open: { url: '/sales/invoices/', label: 'Open Invoices' },
                needs: [{ ok: function () { return S.s.sorders.some(function (o) { return o.delivered > o.invoiced; }); }, text: 'There is nothing delivered that has not been invoiced yet.', go: 'sales-deliver' }],
                what: 'The invoice bills what was actually delivered, with the order\'s price, discount and tax. It carries a due date from the customer\'s payment terms and stays open until it is paid.',
                after: function () { return ['An invoice such as INV-2026-00001 is issued with a due date.', 'The customer now owes you the total, shown under Receivables.', G.enabled('finance') ? 'Your books record the sale: Dr Accounts receivable, Cr Sales revenue and Sales tax payable.' : 'Finance is not part of this plan, so nothing is posted to the books.']; },
                fields: function () { const open = S.s.sorders.filter(function (o) { return o.delivered > o.invoiced; }); return [{ name: 'order', label: 'Order', type: 'select', required: true, col: 6, options: open.map(function (o) { return { value: o.id, label: o.no + ' · ' + G.name('customers', o.customer) + ' · ' + S.qty(o.delivered - o.invoiced) + ' not yet invoiced' }; }), eg: 'first' }, { name: 'qty', label: 'Quantity to invoice', type: 'number', required: true, col: 3, eg: function () { return open.length ? open[0].delivered - open[0].invoiced : 1; } }]; },
                action: 'Issue the invoice',
                run: function (S2, v) {
                    const order = S.find('sorders', v.order);
                    const room = order.delivered - order.invoiced;
                    if (!(v.qty > 0) || v.qty > room + 1e-9) throw G.err('You can invoice between 0 and ' + S.qty(room) + ' on ' + order.no + ': only delivered goods are billed.');
                    const customer = S.find('customers', order.customer);
                    const t = G.lineTotals(v.qty, order.price, order.discount, order.tax);
                    const owedBefore = receivables();
                    const due = S.today(customer.terms || 0);
                    const invoice = { id: S.id('invoices'), no: S.number('INV'), order: order.id, customer: order.customer, item: order.item, qty: v.qty, price: order.price, discount: order.discount, subtotal: t.subtotal, taxAmt: t.tax, total: t.total, paid: 0, credited: 0, returned: 0, due: due, unitCost: order.unitCost, wh: order.wh, status: 'Issued' };
                    S.s.invoices.push(invoice);
                    order.invoiced += v.qty;
                    const entry = S.post('Invoice ' + invoice.no + ' to ' + customer.name, [['1100', t.total, 0], ['4000', 0, t.subtotal], ['2300', 0, t.tax]], 'Sales');
                    return { headline: invoice.no + ' issued for ' + S.money(t.total), changes: [ch('Invoice total', 0, t.total, 'money'), 'Due on ' + S.date(due) + ', ' + customer.terms + ' days from today.', ch('Customers owe you', owedBefore, owedBefore + t.total, 'money')], notes: [S.postText(entry)] };
                },
                records: function () { return invoiceTable(); },
            },
            {
                id: 'sales-pay', title: 'Record the payment', short: 'Cash in', perm: 'sales.invoice.manage', open: { url: '/sales/invoices/', label: 'Open Invoices' },
                needs: [{ ok: function () { return S.s.invoices.some(function (i) { return G.balance(i) > 0; }); }, text: 'There is no invoice with a balance to collect.', go: 'sales-invoice' }],
                what: 'When money arrives, record it against the invoice. You can take part payments. The invoice shows what is left and becomes Paid when nothing is owed.',
                after: function () { return ['The invoice balance falls, and it moves to Part paid or Paid.', 'The amount customers owe you falls by the same amount.', G.enabled('finance') ? 'Your books record the receipt: Dr Bank (or Cash), Cr Accounts receivable.' : 'Finance is not part of this plan, so nothing is posted to the books.']; },
                fields: function () { const open = S.s.invoices.filter(function (i) { return G.balance(i) > 0; }); return [{ name: 'invoice', label: 'Invoice', type: 'select', required: true, col: 5, options: open.map(function (i) { return { value: i.id, label: i.no + ' · ' + G.name('customers', i.customer) + ' · ' + S.money(G.balance(i)) + ' due' }; }), eg: 'first' }, { name: 'amount', label: 'Amount received', type: 'number', required: true, col: 3, eg: function () { return open.length ? G.balance(open[0]) : 0; } }, { name: 'method', label: 'How', type: 'select', required: true, col: 2, options: ['Bank transfer', 'UPI', 'Cheque', 'Cash'].map(function (m) { return { value: m, label: m }; }), eg: 'Bank transfer' }, { name: 'ref', label: 'Reference', type: 'text', col: 2, eg: 'TRF-90412' }]; },
                action: 'Record the payment',
                run: function (S2, v) {
                    const invoice = S.find('invoices', v.invoice);
                    const left = G.balance(invoice);
                    if (!(v.amount > 0) || v.amount > left + 0.005) throw G.err('Enter an amount between 0 and ' + S.money(left) + ', the balance still due on ' + invoice.no + '.');
                    const owedBefore = receivables();
                    const was = invoice.status;
                    invoice.paid += v.amount;
                    refreshInvoice(invoice);
                    S.s.payments.push({ id: S.id('payments'), no: S.number('RCT'), invoice: invoice.id, amount: v.amount, method: v.method, ref: v.ref || '' });
                    const entry = S.post('Payment for ' + invoice.no, [[v.method === 'Cash' ? '1000' : '1010', v.amount, 0], ['1100', 0, v.amount]], 'Sales');
                    return { headline: S.money(v.amount) + ' received for ' + invoice.no, changes: [ch('Balance due on ' + invoice.no, left, left - v.amount, 'money'), ch('Invoice status', was, invoice.status), ch('Customers owe you', owedBefore, owedBefore - v.amount, 'money')], notes: [S.postText(entry)] };
                },
                records: function () { return invoiceTable(); },
            },
            {
                id: 'sales-return', title: 'Take goods back and credit the customer', short: 'A sales return and credit note', perm: 'sales.return.manage', open: { url: '/sales/returns/', label: 'Open Sales returns' },
                needs: [{ ok: function () { return S.s.invoices.some(function (i) { return i.qty - i.returned > 0; }); }, text: 'There is no invoice to return goods against.', go: 'sales-invoice' }],
                what: 'If a customer sends goods back, record the return against the invoice. The goods go back into stock and a credit note reduces what the customer owes, so the books stay honest.',
                after: function () { return [G.enabled('inventory') ? 'Stock in the warehouse rises by the quantity returned, at the cost it left at.' : 'No stock changes, because Inventory is not part of this plan.', 'A credit note reduces the invoice balance (or becomes a refund if it is already paid).', G.enabled('finance') ? 'Your books reverse the sale and the cost of goods sold for those units.' : 'Finance is not part of this plan, so nothing is posted to the books.']; },
                fields: function () { const open = S.s.invoices.filter(function (i) { return i.qty - i.returned > 0; }); return [{ name: 'invoice', label: 'Invoice', type: 'select', required: true, col: 6, options: open.map(function (i) { return { value: i.id, label: i.no + ' · ' + G.name('items', i.item) + ' · up to ' + S.qty(i.qty - i.returned) + ' can come back' }; }), eg: 'first' }, { name: 'qty', label: 'Quantity returned', type: 'number', required: true, col: 3, eg: 1 }, { name: 'reason', label: 'Reason', type: 'text', required: true, col: 3, eg: 'Faulty display' }]; },
                action: 'Record the return',
                run: function (S2, v) {
                    const invoice = S.find('invoices', v.invoice);
                    const room = invoice.qty - invoice.returned;
                    if (!(v.qty > 0) || v.qty > room + 1e-9) throw G.err('You can return between 0 and ' + S.qty(room) + ' on ' + invoice.no + '.');
                    const item = S.find('items', invoice.item);
                    const t = G.lineTotals(v.qty, invoice.price, invoice.discount, S.find('sorders', invoice.order).tax);
                    const changes = [];
                    if (G.enabled('inventory') && invoice.wh) {
                        const moved = S.move({ item: invoice.item, wh: invoice.wh, qty: v.qty, unitCost: invoice.unitCost, kind: 'Sales return' });
                        changes.push(ch('Stock of ' + item.name, moved.before.total, moved.after.total, 'qty', item.unit));
                    }
                    const left = G.balance(invoice);
                    const owedBefore = receivables();
                    invoice.returned += v.qty;
                    invoice.credited += t.total;
                    refreshInvoice(invoice);
                    const note = S.number('CN');
                    const entry = S.post('Credit note ' + note + ' for ' + invoice.no, [['4100', t.subtotal, 0], ['2300', t.tax, 0], ['1100', 0, t.total]], 'Sales');
                    if (G.enabled('inventory') && invoice.wh) S.post('Cost of returned goods for ' + invoice.no, [['1200', v.qty * invoice.unitCost, 0], ['5000', 0, v.qty * invoice.unitCost]], 'Sales');
                    changes.push(ch('Credit note ' + note, 0, t.total, 'money'), ch('Balance due on ' + invoice.no, left, G.balance(invoice), 'money'), ch('Customers owe you', owedBefore, receivables(), 'money'));
                    return { headline: S.qty(v.qty) + ' ' + item.unit + ' returned, credit note ' + note + ' for ' + S.money(t.total), changes: changes, notes: [S.postText(entry), invoice.paid > 0 && G.balance(invoice) === 0 ? 'The invoice was already paid, so this credit becomes money you owe back to the customer.' : null] };
                },
                records: function () { return invoiceTable(); },
            },
        ],
    });
})(window.DRPGuide);
