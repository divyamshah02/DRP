// Guide steps: Production. Recipe (bill of materials), work order, issuing material, recording output, completing.
(function (G) {
    const S = G.S;
    const ch = G.change;
    const needTwoItems = { ok: function () { return S.s.items.length >= 2; }, text: 'A recipe needs a product and at least one material. Add two items (or load sample data).', go: 'inv-item', module: 'inventory' };
    const needWarehouse = { ok: function () { return S.s.warehouses.length > 0; }, text: 'Add a warehouse first.', go: 'inv-warehouse', module: 'inventory' };

    // Quantity of each material a work order needs, scrap included.
    function requirements(order) {
        const bom = S.find('boms', order.bom);
        return bom.lines.map(function (l) { return { item: l.item, need: Math.round(order.qty / bom.outQty * l.qty * (1 + bom.scrap / 100) * 1000) / 1000 }; });
    }
    function woLabel(w) { return w.no + ' · ' + G.name('items', S.find('boms', w.bom).product) + ' × ' + S.qty(w.qty); }
    function woTable() {
        return G.table('Work orders', [G.col('no', 'Number'), G.col('product', 'Making'), G.col('qty', 'Planned', 'end'), G.col('made', 'Made', 'end'), G.col('scrap', 'Scrap', 'end'), G.col('status', 'Status')],
            S.s.workorders.slice().reverse().map(function (w) { return { no: w.no, product: G.name('items', S.find('boms', w.bom).product), qty: S.qty(w.qty), made: S.qty(w.made), scrap: S.qty(w.scrap), status: G.badge(w.status, w.status === 'Completed' ? 'success' : w.status === 'Released' ? '' : 'primary') }; }), 'No work orders yet.');
    }
    function wipValue() { return S.s.workorders.reduce(function (t, w) { return t + Math.max(0, w.matCost - w.made * (w.unitCost || 0)); }, 0); }

    G.addModule({
        key: 'production', name: 'Production', icon: 'factory', order: 30, story: 'Make', storyText: 'Turn materials into finished goods.',
        tagline: 'Turn materials into finished goods, and know what each one cost.',
        intro: function () { return 'Describe the recipe once, then run jobs against it. Materials come out of stock and finished goods go back in at the real cost.' + (G.enabled('inventory') ? '' : ' This plan has no Inventory module, so the full material and finished-goods flow needs it added.') + (G.enabled('finance') ? ' Work in progress is tracked in your books.' : ''); },
        steps: [
            {
                id: 'prod-bom', title: 'Write the recipe', short: 'A bill of materials', perm: 'production.bom.manage', open: { url: '/production/boms/', label: 'Open Bills of materials' }, needs: [needTwoItems],
                what: 'A bill of materials lists what goes into one batch of a product: each material, how much, and an allowance for scrap. The system uses current stock cost to tell you what one unit costs to make.',
                after: ['The recipe is saved as BOM-00001 and can be used by any number of work orders.', 'You see the material cost of one finished unit.', 'Nothing in stock moves: a recipe is only a plan.'],
                fields: function () { const items = S.itemOpts(); return [{ name: 'product', label: 'Finished product', type: 'select', required: true, col: 6, options: items, eg: 'last' }, { name: 'out', label: 'Makes (units)', type: 'number', required: true, col: 3, eg: 1 }, { name: 'scrap', label: 'Scrap allowance (%)', type: 'number', col: 3, eg: 2.5 }, { type: 'heading', label: 'Materials used' }, { name: 'm1', label: 'Material 1', type: 'select', required: true, col: 5, options: items, eg: 'first' }, { name: 'q1', label: 'Quantity', type: 'number', required: true, col: 2, eg: 2 }, { name: 'm2', label: 'Material 2', type: 'select', col: 3, options: items, eg: function () { return S.s.items.length > 2 ? S.s.items[1].id : undefined; } }, { name: 'q2', label: 'Quantity', type: 'number', col: 2, eg: 1 }]; },
                action: 'Save the recipe',
                run: function (S2, v) {
                    const lines = [{ item: v.m1, qty: v.q1 }].concat(v.m2 && v.q2 ? [{ item: v.m2, qty: v.q2 }] : []);
                    if (!(v.out > 0) || !(v.q1 > 0)) throw G.err('The quantities must be more than zero.');
                    if (lines.some(function (l) { return String(l.item) === String(v.product); })) throw G.err('A product cannot be a material of itself.');
                    if (lines.length === 2 && String(lines[0].item) === String(lines[1].item)) throw G.err('Choose two different materials, or leave Material 2 empty.');
                    const bom = { id: S.id('boms'), no: S.number('BOM'), product: v.product, outQty: v.out, scrap: v.scrap || 0, lines: lines };
                    const cost = lines.reduce(function (t, l) { return t + l.qty * (1 + bom.scrap / 100) * S.avgCost(l.item); }, 0) / v.out;
                    S.s.boms.push(bom);
                    return { headline: bom.no + ' saved for ' + G.name('items', v.product), changes: ['One batch makes ' + S.qty(v.out) + ' ' + G.unit(v.product) + ' and uses ' + lines.map(function (l) { return S.qty(l.qty) + ' ' + G.name('items', l.item); }).join(' and ') + '.', ch('Material cost per unit', 0, cost, 'money')], notes: [cost === 0 ? 'The cost shows zero because those materials have no stock or cost yet. Bring stock in first for a real figure.' : null] };
                },
                records: function () { return G.table('Bills of materials', [G.col('no', 'Number'), G.col('product', 'Product'), G.col('uses', 'Uses'), G.col('scrap', 'Scrap', 'end')], S.s.boms.map(function (b) { return { no: b.no, product: G.name('items', b.product), uses: b.lines.map(function (l) { return S.qty(l.qty) + ' × ' + G.name('items', l.item); }).join(', '), scrap: b.scrap + '%' }; })); },
            },
            {
                id: 'prod-order', title: 'Plan a work order', short: 'Decide how many to make', perm: 'production.order.manage', open: { url: '/production/work-orders/', label: 'Open Work orders' },
                needs: [{ ok: function () { return S.s.boms.length > 0; }, text: 'Write a recipe first.', go: 'prod-bom' }, needWarehouse],
                what: 'A work order is a job: make this many of this product, taking materials from one warehouse and putting finished goods into another. The system works out what is needed and whether you have it.',
                after: ['The work order is Released and ready for the shop floor.', 'You see each material required, scrap included, against what is on hand.', 'No stock moves until you issue the materials.'],
                fields: function () { return [{ name: 'bom', label: 'Recipe', type: 'select', required: true, col: 5, options: S.opts('boms', function (b) { return b.no + ' · ' + G.name('items', b.product); }), eg: 'last' }, { name: 'qty', label: 'How many to make', type: 'number', required: true, col: 3, eg: 10 }, { name: 'due', label: 'Due', type: 'date', col: 4, eg: function () { return S.today(7); } }, { name: 'src', label: 'Take materials from', type: 'select', required: true, col: 6, options: S.whOpts(), eg: 'first' }, { name: 'tgt', label: 'Put finished goods in', type: 'select', required: true, col: 6, options: S.whOpts(), eg: 'last' }]; },
                action: 'Release the work order',
                run: function (S2, v) {
                    if (!(v.qty > 0)) throw G.err('Quantity must be more than zero.');
                    const order = { id: S.id('workorders'), no: S.number('WO'), bom: v.bom, qty: v.qty, due: v.due, src: v.src, tgt: v.tgt, status: 'Released', made: 0, scrap: 0, matCost: 0, unitCost: 0, issued: false };
                    S.s.workorders.push(order);
                    const lines = requirements(order).map(function (r) { const have = S.onHand(r.item, v.src); return G.name('items', r.item) + ': needs ' + S.qty(r.need) + ' ' + G.unit(r.item) + ', has ' + S.qty(have) + (have >= r.need ? ' (enough)' : ' (short by ' + S.qty(r.need - have) + ')'); });
                    return { headline: order.no + ' released to make ' + S.qty(v.qty) + ' ' + G.unit(S.find('boms', v.bom).product), changes: [ch('Status', 'New', 'Released')].concat(lines) };
                },
                records: function () { return woTable(); },
            },
            {
                id: 'prod-issue', title: 'Issue the materials', short: 'Stock leaves for the job', perm: 'production.order.manage', open: { url: '/production/work-orders/', label: 'Open Work orders' },
                needs: [{ ok: function () { return S.s.workorders.some(function (w) { return !w.issued; }); }, text: 'There is no work order waiting for materials.', go: 'prod-order' }],
                what: 'Issuing sends the required materials from stores to the job. If any material is short the whole issue is refused and nothing moves, so a half-built job cannot happen by accident.',
                after: function () { return ['Each material falls in the source warehouse by the amount required.', 'The cost of those materials is added to the job.', G.enabled('finance') ? 'Your books move the value from Inventory to Work in progress.' : 'Finance is not part of this plan, so nothing is posted to the books.', 'The work order moves to In progress.']; },
                fields: function () { return [{ name: 'wo', label: 'Work order', type: 'select', required: true, col: 8, options: S.opts('workorders', woLabel, function (w) { return !w.issued; }), eg: 'first' }]; },
                action: 'Issue the materials',
                run: function (S2, v) {
                    const order = S.find('workorders', v.wo);
                    const need = requirements(order);
                    const short = need.filter(function (r) { return S.onHand(r.item, order.src) < r.need - 1e-9; });
                    if (short.length) throw G.err('Not enough material to start ' + order.no + '. ' + short.map(function (r) { return G.name('items', r.item) + ' needs ' + S.qty(r.need) + ' but ' + G.name('warehouses', order.src) + ' has ' + S.qty(S.onHand(r.item, order.src)); }).join('; ') + '. Bring stock in first.');
                    let cost = 0;
                    const changes = need.map(function (r) {
                        const moved = S.move({ item: r.item, wh: order.src, qty: -r.need, kind: 'Issued to ' + order.no });
                        cost += moved.value;
                        return ch(G.name('items', r.item) + ' on hand', moved.before.qty, moved.after.qty, 'qty', G.unit(r.item));
                    });
                    order.matCost = cost;
                    order.issued = true;
                    order.status = 'In progress';
                    order.unitCost = cost / order.qty;
                    const entry = S.post('Materials issued to ' + order.no, [['1210', cost, 0], ['1200', 0, cost]], 'Production');
                    return { headline: 'Materials for ' + order.no + ' issued, worth ' + S.money(cost), changes: [ch('Status', 'Released', 'In progress')].concat(changes, [ch('Work in progress', wipValue() - cost, wipValue(), 'money')]), notes: [S.postText(entry)] };
                },
                records: function () { return woTable(); },
            },
            {
                id: 'prod-output', title: 'Record what was made', short: 'Finished goods come in', perm: 'production.order.manage', open: { url: '/production/work-orders/', label: 'Open Work orders' },
                needs: [{ ok: function () { return S.s.workorders.some(function (w) { return w.issued && w.status === 'In progress'; }); }, text: 'No work order has had its materials issued yet.', go: 'prod-issue' }],
                what: 'As units come off the line, record how many were good and how many were scrapped. Good units go into stock at the cost of the materials that built them, so cost flows through to the finished product.',
                after: function () { return ['Finished goods stock rises in the target warehouse, valued at the real material cost per unit.', 'Scrap is recorded against the job, so you can see wastage.', G.enabled('finance') ? 'Your books move the value from Work in progress to Inventory.' : 'Finance is not part of this plan, so nothing is posted to the books.']; },
                fields: function () { return [{ name: 'wo', label: 'Work order', type: 'select', required: true, col: 6, options: S.opts('workorders', woLabel, function (w) { return w.issued && w.status === 'In progress'; }), eg: 'first' }, { name: 'made', label: 'Good units made', type: 'number', required: true, col: 3, eg: 10 }, { name: 'scrap', label: 'Scrapped units', type: 'number', col: 3, eg: 1 }]; },
                action: 'Record the output',
                run: function (S2, v) {
                    const order = S.find('workorders', v.wo);
                    const room = order.qty - order.made;
                    if (!(v.made > 0) || v.made > room + 1e-9) throw G.err('You can record between 0 and ' + S.qty(room) + ' good units on ' + order.no + '.');
                    const product = S.find('boms', order.bom).product;
                    const moved = S.move({ item: product, wh: order.tgt, qty: v.made, unitCost: order.unitCost, kind: 'Made on ' + order.no });
                    order.made += v.made;
                    order.scrap += v.scrap || 0;
                    const entry = S.post('Finished goods from ' + order.no, [['1200', v.made * order.unitCost, 0], ['1210', 0, v.made * order.unitCost]], 'Production');
                    return { headline: S.qty(v.made) + ' ' + G.unit(product) + ' of ' + G.name('items', product) + ' made', changes: [ch(G.name('items', product) + ' on hand', moved.before.total, moved.after.total, 'qty', G.unit(product)), ch('Cost per unit made', 0, order.unitCost, 'money'), ch('Made on ' + order.no, order.made - v.made, order.made, 'qty'), ch('Scrap on ' + order.no, order.scrap - (v.scrap || 0), order.scrap, 'qty')], notes: [S.postText(entry)] };
                },
                records: function () { return woTable(); },
            },
            {
                id: 'prod-complete', title: 'Complete the work order', short: 'Close the job', perm: 'production.order.manage', open: { url: '/production/work-orders/', label: 'Open Work orders' },
                needs: [{ ok: function () { return S.s.workorders.some(function (w) { return w.made > 0 && w.status !== 'Completed'; }); }, text: 'Record some output on a work order first.', go: 'prod-output' }],
                what: 'Completing closes the job. Anything left in work in progress, such as the material that became scrap, is cleared to an expense so the job ends with a clean zero. You see how the plan compared with reality.',
                after: function () { return ['The work order becomes Completed and cannot take more output.', 'You see the yield: good units against planned units.', G.enabled('finance') ? 'Leftover work in progress is written off to General expenses, so nothing is stuck on the balance sheet.' : 'Finance is not part of this plan, so nothing is posted to the books.']; },
                fields: function () { return [{ name: 'wo', label: 'Work order', type: 'select', required: true, col: 8, options: S.opts('workorders', woLabel, function (w) { return w.made > 0 && w.status !== 'Completed'; }), eg: 'first' }]; },
                action: 'Complete the job',
                run: function (S2, v) {
                    const order = S.find('workorders', v.wo);
                    const leftover = Math.max(0, Math.round((order.matCost - order.made * order.unitCost) * 100) / 100);
                    order.status = 'Completed';
                    const entry = leftover > 0.01 ? S.post('Production variance on ' + order.no, [['6000', leftover, 0], ['1210', 0, leftover]], 'Production') : null;
                    return { headline: order.no + ' completed', changes: [ch('Status', 'In progress', 'Completed'), ch('Made against planned', order.qty, order.made, 'qty'), 'Yield ' + Math.round(order.made / order.qty * 100) + '% with ' + S.qty(order.scrap) + ' scrapped.', ch('Cleared from work in progress', 0, leftover, 'money')], notes: [leftover > 0.01 ? S.postText(entry) : 'Nothing was left in work in progress.'] };
                },
                records: function () { return woTable(); },
            },
        ],
    });
})(window.DRPGuide);
