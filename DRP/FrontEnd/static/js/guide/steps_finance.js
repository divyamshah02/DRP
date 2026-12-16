// Guide steps: Finance & Accounts. Accounts, bills, payments, journals and the reports built from them.
(function (G) {
    const S = G.S;
    const ch = G.change;
    const needBill = { ok: function () { return S.s.bills.some(function (b) { return b.total - b.paid > 0.004; }); }, text: 'There is no bill waiting to be paid.', go: 'fin-bill' };
    const balanceOf = function (code) { const t = S.trial().find(function (a) { return a.code === code; }); return t ? t.net : 0; };
    const accountOpts = function (filter) { return S.s.accounts.filter(filter || function () { return true; }).map(function (a) { return { value: a.code, label: a.code + ' · ' + a.name }; }); };

    function reports() {
        const rows = S.trial();
        const by = function (type) { return rows.filter(function (r) { return r.type === type && (Math.abs(r.dr) + Math.abs(r.cr) > 0); }); };
        const income = by('income').reduce(function (t, r) { return t - r.net; }, 0);
        const expense = by('expense').reduce(function (t, r) { return t + r.net; }, 0);
        const profit = income - expense;
        const pl = by('income').map(function (r) { return { name: r.name, amount: S.money(-r.net) }; }).concat([{ name: 'Total income', amount: G.badge(S.money(income), 'success') }])
            .concat(by('expense').map(function (r) { return { name: r.name, amount: S.money(r.net) }; }), [{ name: 'Total expenses', amount: G.badge(S.money(expense), 'warning') }, { name: profit >= 0 ? 'Profit' : 'Loss', amount: G.badge(S.money(Math.abs(profit)), profit >= 0 ? 'success' : 'danger') }]);
        const assets = by('asset').map(function (r) { return { name: r.name, amount: S.money(r.net) }; });
        const liab = by('liability').map(function (r) { return { name: r.name, amount: S.money(-r.net) }; }).concat(by('equity').map(function (r) { return { name: r.name, amount: S.money(-r.net) }; }), [{ name: 'Profit so far this year', amount: S.money(profit) }]);
        const totalAssets = by('asset').reduce(function (t, r) { return t + r.net; }, 0);
        const cols = [G.col('name', 'Account'), G.col('amount', 'Amount', 'end')];
        const sum = rows.reduce(function (t, r) { return { dr: t.dr + r.dr, cr: t.cr + r.cr }; }, { dr: 0, cr: 0 });
        return [
            G.table('Profit and loss', cols, pl, 'Nothing posted yet.', 30),
            G.table('What you own (assets)', cols, assets.concat([{ name: 'Total assets', amount: G.badge(S.money(totalAssets), 'primary') }]), 'Nothing posted yet.', 30),
            G.table('What you owe and the owners\' share', cols, liab, 'Nothing posted yet.', 30),
            G.table('Trial balance (debits must equal credits)', [G.col('code', 'Code'), G.col('name', 'Account'), G.col('dr', 'Debit', 'end'), G.col('cr', 'Credit', 'end')],
                rows.filter(function (r) { return r.dr || r.cr; }).map(function (r) { return { code: r.code, name: r.name, dr: r.dr ? S.money(r.dr) : '', cr: r.cr ? S.money(r.cr) : '' }; }).concat([{ code: '', name: 'Totals', dr: G.badge(S.money(sum.dr), 'primary'), cr: G.badge(S.money(sum.cr), Math.abs(sum.dr - sum.cr) < 0.01 ? 'success' : 'danger') }]), '', 30),
            G.table('Journal entries, newest first', [G.col('no', 'Entry'), G.col('date', 'Date'), G.col('memo', 'What it is'), G.col('src', 'From'), G.col('amount', 'Amount', 'end')],
                S.s.journal.slice().reverse().map(function (j) { return { no: j.no, date: S.date(j.date), memo: j.memo, src: j.src, amount: S.money(j.lines.reduce(function (t, l) { return t + l.dr; }, 0)) }; }), '', 10),
        ];
    }

    G.addModule({
        key: 'finance', name: 'Finance & Accounts', icon: 'wallet', order: 60, story: 'Books', storyText: 'Everything above lands here, balanced.',
        tagline: 'Every document lands in the books, balanced to the paisa.',
        intro: function () {
            const feeders = [['sales', 'invoices, payments and deliveries'], ['procurement', 'goods receipts and returns'], ['production', 'work in progress'], ['hr', 'payroll']].filter(function (f) { return G.enabled(f[0]); }).map(function (f) { return f[1]; });
            return 'Journals, bills and reports. ' + (feeders.length ? 'You do not type entries for ' + feeders.join(', ') + ': those post here by themselves, and cancelling a document reverses its entry.' : 'Other modules in your plan can post here by themselves when you add them.');
        },
        steps: [
            {
                id: 'fin-account', title: 'Add an account', short: 'Extend the chart of accounts', perm: 'finance.account.manage', open: { url: '/finance/accounts/', label: 'Open Chart of accounts' },
                what: 'The chart of accounts is the list of places money can be recorded: bank, receivables, sales, rent and so on. A standard chart is ready for you; add an account when you want to see something on its own line in the reports.',
                after: ['The account appears in the chart and can be used in bills and journals.', 'It shows in the reports as soon as something is posted to it.', 'Account codes must be unique.'],
                fields: function () { return [{ name: 'code', label: 'Account code', type: 'text', required: true, col: 3, eg: '6300' }, { name: 'name', label: 'Account name', type: 'text', required: true, col: 5, eg: 'Office supplies' }, { name: 'type', label: 'Type', type: 'select', required: true, col: 4, options: [{ value: 'asset', label: 'Asset' }, { value: 'liability', label: 'Liability' }, { value: 'equity', label: 'Equity' }, { value: 'income', label: 'Income' }, { value: 'expense', label: 'Expense' }], eg: 'expense' }]; },
                action: 'Add account',
                run: function (S2, v) {
                    const code = v.code.trim();
                    if (S.s.accounts.some(function (a) { return a.code === code; })) throw G.err('The code ' + code + ' is already used by ' + S.accountName(code) + '.');
                    const before = S.s.accounts.length;
                    S.s.accounts.push({ code: code, name: v.name.trim(), type: v.type });
                    S.s.accounts.sort(function (a, b) { return a.code.localeCompare(b.code); });
                    return { headline: code + ' ' + v.name.trim() + ' added', changes: [ch('Accounts', before, before + 1), 'It can now be picked on bills and journals.'] };
                },
                records: function () { return G.table('Chart of accounts', [G.col('code', 'Code'), G.col('name', 'Account'), G.col('type', 'Type')], S.s.accounts.map(function (a) { return { code: a.code, name: a.name, type: a.type }; }), '', 30); },
            },
            {
                id: 'fin-bill', title: 'Record a bill', short: 'Rent, repairs, anything you owe', perm: 'finance.bill.manage', open: { url: '/finance/bills/', label: 'Open Bills and expenses' },
                what: 'A bill is money you owe for something that is not stock: rent, repairs, supplies. Record it when it arrives and the system owes it as a payable until you pay.',
                after: ['The bill is posted with its due date.', 'An expense appears in the profit and loss.', 'Accounts payable rises by the full amount, tax included, and input tax is shown separately.'],
                fields: function () { return [{ name: 'supplier', label: 'Who sent it', type: 'text', required: true, col: 4, eg: 'Harbor Properties' }, { name: 'account', label: 'Expense account', type: 'select', required: true, col: 4, options: accountOpts(function (a) { return a.type === 'expense'; }), eg: '6200' }, { name: 'amount', label: 'Amount before tax', type: 'number', required: true, col: 4, eg: 40000 }, { name: 'tax', label: 'Tax', type: 'select', col: 4, options: S.taxOpts(), eg: 4 }, { name: 'due', label: 'Due on', type: 'date', col: 4, eg: function () { return S.today(14); } }, { name: 'ref', label: 'Their reference', type: 'text', col: 4, eg: 'RENT-DEC' }]; },
                action: 'Post the bill',
                run: function (S2, v) {
                    if (!(v.amount > 0)) throw G.err('The amount must be more than zero.');
                    const t = G.lineTotals(1, v.amount, 0, v.tax);
                    const bill = { id: S.id('bills'), no: S.number('BILL'), supplier: v.supplier.trim(), account: v.account, amount: v.amount, taxAmt: t.tax, total: t.total, due: v.due, paid: 0 };
                    S.s.bills.push(bill);
                    const apBefore = -balanceOf('2000');
                    const entry = S.post('Bill ' + bill.no + ' from ' + bill.supplier, [[v.account, v.amount, 0], ['1300', t.tax, 0], ['2000', 0, t.total]], 'Bills');
                    return { headline: bill.no + ' for ' + S.money(t.total) + ' posted', changes: [ch(S.accountName(v.account), 0, v.amount, 'money'), ch('Accounts payable', apBefore, apBefore + t.total, 'money'), 'Due on ' + S.date(v.due) + '.'], notes: [S.postText(entry)] };
                },
                records: function () { return G.table('Bills', [G.col('no', 'Number'), G.col('from', 'From'), G.col('due', 'Due'), G.col('total', 'Total', 'end'), G.col('left', 'Still owed', 'end')], S.s.bills.slice().reverse().map(function (b) { return { no: b.no, from: b.supplier, due: S.date(b.due), total: S.money(b.total), left: S.money(b.total - b.paid) }; }), 'No bills yet.'); },
            },
            {
                id: 'fin-pay', title: 'Pay a bill', short: 'Money goes out', perm: 'finance.bill.manage', open: { url: '/finance/bills/', label: 'Open Bills and expenses' }, needs: [needBill],
                what: 'Pay all or part of a bill from the bank or cash. The payable shrinks by what you paid and the bank balance falls by the same amount.',
                after: ['The bill shows what is still owed, or is cleared.', 'Accounts payable falls and the bank (or cash) balance falls by the same amount.', 'The payment is a journal entry you can trace back to the bill.'],
                fields: function () { const open = S.s.bills.filter(function (b) { return b.total - b.paid > 0.004; }); return [{ name: 'bill', label: 'Bill', type: 'select', required: true, col: 5, options: open.map(function (b) { return { value: b.id, label: b.no + ' · ' + b.supplier + ' · ' + S.money(b.total - b.paid) + ' owed' }; }), eg: 'first' }, { name: 'amount', label: 'Amount paid', type: 'number', required: true, col: 3, eg: function () { return open.length ? open[0].total - open[0].paid : 0; } }, { name: 'from', label: 'Paid from', type: 'select', required: true, col: 4, options: [{ value: '1010', label: 'Bank' }, { value: '1000', label: 'Cash' }], eg: '1010' }]; },
                action: 'Record the payment',
                run: function (S2, v) {
                    const bill = S.find('bills', v.bill);
                    const left = Math.round((bill.total - bill.paid) * 100) / 100;
                    if (!(v.amount > 0) || v.amount > left + 0.005) throw G.err('Enter an amount between 0 and ' + S.money(left) + ', what is still owed on ' + bill.no + '.');
                    const bankBefore = balanceOf(v.from);
                    const apBefore = -balanceOf('2000');
                    bill.paid += v.amount;
                    const entry = S.post('Payment for ' + bill.no, [['2000', v.amount, 0], [v.from, 0, v.amount]], 'Bills');
                    return { headline: S.money(v.amount) + ' paid on ' + bill.no, changes: [ch('Still owed on ' + bill.no, left, left - v.amount, 'money'), ch('Accounts payable', apBefore, apBefore - v.amount, 'money'), ch(S.accountName(v.from), bankBefore, bankBefore - v.amount, 'money')], notes: [S.postText(entry)] };
                },
                records: function () { return G.table('Bills', [G.col('no', 'Number'), G.col('from', 'From'), G.col('total', 'Total', 'end'), G.col('left', 'Still owed', 'end')], S.s.bills.slice().reverse().map(function (b) { return { no: b.no, from: b.supplier, total: S.money(b.total), left: S.money(b.total - b.paid) }; }), 'No bills yet.'); },
            },
            {
                id: 'fin-journal', title: 'Make a manual entry', short: 'For anything else', perm: 'finance.journal.manage', open: { url: '/finance/journals/', label: 'Open Journal entries' },
                what: 'A journal entry moves value between two accounts, one debited and one credited. Use it for things no other screen covers, such as an owner putting in cash. The system refuses an entry that does not balance.',
                after: ['The entry is posted with its own number and date.', 'The two account balances change by the amount, in opposite directions.', 'The trial balance still balances, always.'],
                fields: function () { return [{ name: 'memo', label: 'What is this for', type: 'text', required: true, col: 6, eg: 'Owner put in more capital' }, { name: 'dr', label: 'Debit (receives)', type: 'select', required: true, col: 3, options: accountOpts(), eg: '1010' }, { name: 'cr', label: 'Credit (gives)', type: 'select', required: true, col: 3, options: accountOpts(), eg: '3000' }, { name: 'amount', label: 'Amount', type: 'number', required: true, col: 3, eg: 250000 }]; },
                action: 'Post the entry',
                run: function (S2, v) {
                    if (String(v.dr) === String(v.cr)) throw G.err('Debit and credit must be different accounts.');
                    if (!(v.amount > 0)) throw G.err('The amount must be more than zero.');
                    const a = balanceOf(v.dr);
                    const b = balanceOf(v.cr);
                    const entry = S.post(v.memo.trim(), [[v.dr, v.amount, 0], [v.cr, 0, v.amount]], 'Manual');
                    if (!entry) throw G.err('Finance & Accounts is not part of this plan, so there are no books to post to.');
                    return { headline: entry.no + ' posted for ' + S.money(v.amount), changes: [ch(S.accountName(v.dr), a, a + v.amount, 'money'), ch(S.accountName(v.cr), b, b - v.amount, 'money')], notes: ['Balances here are shown as debit minus credit.'] };
                },
                records: function () { return reports()[4]; },
            },
            {
                id: 'fin-reports', title: 'Read the reports', short: 'Profit, position and balance', perm: 'finance.report.view', open: { url: '/finance/reports/profit-and-loss/', label: 'Open Profit and loss' },
                what: 'Every report is built from the same journal, so they always agree. Profit and loss shows income against expenses, the balance sheet shows what you own and owe, and the trial balance proves debits equal credits.',
                after: ['Nothing changes here: these are live views of everything above.', 'Do more steps in other modules and come back: the figures move with them.'],
                view: function () { return reports(); },
            },
        ],
    });
})(window.DRPGuide);
