// Guide steps: Administration. Company settings, branches, tax, numbering, roles, users, approvals, branding, tasks and the audit log.
(function (G) {
    const S = G.S;
    const ch = G.change;

    const MENUS = {
        inventory: ['Stock', 'Items', 'Warehouses', 'Stock entries'], procurement: ['Vendors', 'Purchase requests', 'Purchase orders', 'Goods receipts'], sales: ['Customers', 'Quotations', 'Sales orders', 'Invoices'],
        production: ['Bills of materials', 'Work orders'], hr: ['Employees', 'Attendance', 'Leave', 'Payroll'], finance: ['Journal entries', 'Bills', 'Reports'],
    };
    const LEVELS = [['view', 'can look at'], ['manage', 'can create and edit'], ['approve', 'can approve']];
    const DOCS = [['PO', 'Purchase order'], ['PR', 'Purchase request'], ['GRN', 'Goods receipt'], ['SQ', 'Sales quotation'], ['SO', 'Sales order'], ['DC', 'Delivery challan'], ['INV', 'Invoice'], ['WO', 'Work order'], ['BOM', 'Bill of materials'], ['EMP', 'Employee code'], ['BILL', 'Bill']];

    function roleOptions() {
        const options = [];
        G.registry.filter(function (m) { return m.key !== 'admin' && G.enabled(m.key); }).forEach(function (m) {
            LEVELS.forEach(function (l) { options.push({ value: m.key + '.' + l[0], label: m.name + ': ' + l[1] }); });
        });
        options.push({ value: 'core.tasks', label: 'Tasks and documents: use' });
        return options;
    }

    function menusFor(perms) {
        const keys = Array.from(new Set(perms.map(function (p) { return p.split('.')[0]; })));
        return keys.filter(function (k) { return MENUS[k]; }).map(function (k) {
            const modules = G.registry.find(function (m) { return m.key === k; });
            return (modules ? modules.name : k) + ' › ' + MENUS[k].join(', ');
        });
    }

    function allRoles() {
        return [{ value: 'Administrator', label: 'Administrator (everything)' }].concat(S.s.roles.map(function (r) { return { value: r.name, label: r.name }; }));
    }

    G.addModule({
        key: 'admin', name: 'Administration', icon: 'settings', order: 90, story: 'Control', storyText: 'Who can do what, and how it looks.',
        tagline: 'Set up the company, the people and the rules once.',
        intro: 'This is where an administrator shapes the system: how money is shown, who can do what, which documents need sign-off, and how the workspace looks. Changes here reach every other tab of this guide.',
        steps: [
            {
                id: 'adm-company', title: 'Set up the company', short: 'Currency, dates, time zone', perm: 'core.settings.manage', open: { url: '/settings/', label: 'Open Company settings' },
                what: 'Company settings decide how amounts and dates look everywhere. Pick a currency and every price, total and report switches to it. Try it and then look at an invoice or a stock value in another tab.',
                after: ['Every amount in the guide now uses the new currency symbol and number style.', 'Dates use the format you chose.', 'Existing documents are not recalculated: only how they are shown changes.'],
                fields: function () { const s = S.s.settings; return [{ name: 'company', label: 'Company name', type: 'text', required: true, col: 6, value: s.company, eg: 'Dynamic Labz Private Limited' }, { name: 'currency', label: 'Currency', type: 'select', required: true, col: 3, options: [{ value: '₹', label: '₹ Indian rupee' }, { value: '$', label: '$ US dollar' }, { value: '€', label: '€ Euro' }, { value: '£', label: '£ Pound' }], value: s.currency, eg: '₹' }, { name: 'dateFormat', label: 'Date format', type: 'select', required: true, col: 3, options: [{ value: 'DD/MM/YYYY', label: '31/12/2026' }, { value: 'MM/DD/YYYY', label: '12/31/2026' }, { value: 'YYYY-MM-DD', label: '2026-12-31' }], value: s.dateFormat, eg: 'DD/MM/YYYY' }, { name: 'timezone', label: 'Time zone', type: 'select', required: true, col: 6, options: ['Asia/Kolkata', 'Asia/Dubai', 'Europe/London', 'America/New_York', 'UTC'].map(function (t) { return { value: t, label: t }; }), value: s.timezone, eg: 'Asia/Kolkata' }]; },
                action: 'Save settings',
                run: function (S2, v) {
                    const before = { money: S.money(1234567.5), date: S.date('2026-12-31') };
                    Object.assign(S.s.settings, { company: v.company.trim(), currency: v.currency, dateFormat: v.dateFormat, timezone: v.timezone });
                    return { headline: 'Settings saved for ' + v.company.trim(), changes: [ch('A sample amount shows as', before.money, S.money(1234567.5)), ch('A sample date shows as', before.date, S.date('2026-12-31'))], notes: ['Open another tab: every price and total there now uses ' + v.currency + '.'] };
                },
                records: function () { const s = S.s.settings; return G.table('Current settings', [G.col('k', 'Setting'), G.col('v', 'Value')], [{ k: 'Company', v: s.company || 'Not set yet' }, { k: 'Currency', v: s.currency }, { k: 'Date format', v: s.dateFormat }, { k: 'Time zone', v: s.timezone }]); },
            },
            {
                id: 'adm-branch', title: 'Add a branch', short: 'Offices and sites', perm: 'core.branch.manage', open: { url: '/branches/', label: 'Open Branches' },
                what: 'A branch is a location of the company. People can be limited to certain branches, and warehouses belong to one, so each site sees only its own world.',
                after: ['The branch appears in the Branches list.', 'It can be chosen on warehouses and when you add a user.'],
                fields: function () { return [{ name: 'name', label: 'Branch name', type: 'text', required: true, col: 6, eg: 'Ahmedabad plant' }, { name: 'city', label: 'City', type: 'text', col: 6, eg: 'Ahmedabad' }]; },
                action: 'Add branch',
                run: function (S2, v) {
                    if (S.s.branches.some(function (b) { return b.name.toLowerCase() === v.name.trim().toLowerCase(); })) throw G.err('A branch called "' + v.name.trim() + '" already exists.');
                    const before = S.s.branches.length;
                    S.s.branches.push({ id: S.id('branches'), name: v.name.trim(), city: v.city || '' });
                    return { headline: v.name.trim() + ' added', changes: [ch('Branches', before, before + 1)] };
                },
                records: function () { return G.table('Branches', [G.col('name', 'Branch'), G.col('city', 'City')], S.s.branches.map(function (b) { return { name: b.name, city: b.city }; })); },
            },
            {
                id: 'adm-tax', title: 'Add a tax rate', short: 'GST and other taxes', perm: 'core.settings.manage', open: { url: '/settings/tax-rates/', label: 'Open Tax rates' },
                what: 'Tax rates are the percentages added to quotations, orders and bills. Create each one once and everybody picks it from a list, so the same tax is never typed two ways.',
                after: ['The rate appears in the tax drop-downs of purchase orders, quotations and bills.', 'It is used to work out the tax line on each document.'],
                fields: function () { return [{ name: 'name', label: 'Name', type: 'text', required: true, col: 6, eg: 'GST 28%' }, { name: 'rate', label: 'Rate (%)', type: 'number', required: true, col: 3, eg: 28 }]; },
                action: 'Add tax rate',
                run: function (S2, v) {
                    if (v.rate < 0 || v.rate > 100) throw G.err('A tax rate must be between 0 and 100.');
                    if (S.s.taxes.some(function (t) { return t.name.toLowerCase() === v.name.trim().toLowerCase(); })) throw G.err('A tax rate called "' + v.name.trim() + '" already exists.');
                    const before = S.s.taxes.length;
                    S.s.taxes.push({ id: S.id('taxes'), name: v.name.trim(), rate: v.rate });
                    return { headline: v.name.trim() + ' added', changes: [ch('Tax rates', before, before + 1), 'On ' + S.money(10000) + ' it adds ' + S.money(10000 * v.rate / 100) + '.'] };
                },
                records: function () { return G.table('Tax rates', [G.col('name', 'Name'), G.col('rate', 'Rate', 'end')], S.s.taxes.map(function (t) { return { name: t.name, rate: t.rate + '%' }; })); },
            },
            {
                id: 'adm-numbering', title: 'Choose document numbers', short: 'Prefix, digits, year', perm: 'core.settings.manage', open: { url: '/administration/numbering/', label: 'Open Document numbering' },
                what: 'Every document gets a number. Choose the prefix, how many digits, and whether the year is part of it. The next document of that kind uses the new style; numbers already issued are never changed.',
                after: ['The next document of that kind is numbered in the new style.', 'Numbers that already exist stay exactly as they were, so nothing is ever renumbered.', 'The counter carries on, so a number is never used twice.'],
                fields: function () { return [{ name: 'kind', label: 'Document', type: 'select', required: true, col: 4, options: DOCS.map(function (d) { return { value: d[0], label: d[1] }; }), eg: 'PO' }, { name: 'prefix', label: 'Prefix', type: 'text', required: true, col: 3, eg: 'PUR' }, { name: 'digits', label: 'Digits', type: 'number', required: true, col: 2, eg: 4 }, { name: 'year', label: 'Include the year', type: 'checkbox', col: 3, eg: false }]; },
                action: 'Save the numbering',
                run: function (S2, v) {
                    const digits = Math.round(v.digits);
                    if (digits < 3 || digits > 8) throw G.err('Use between 3 and 8 digits.');
                    const prefix = v.prefix.trim().toUpperCase().replace(/[^A-Z0-9]/g, '');
                    if (!prefix) throw G.err('The prefix can only use letters and numbers.');
                    const old = S.previewNumber(v.kind, S.s.settings.numbering[v.kind] || {});
                    S.s.settings.numbering[v.kind] = { prefix: prefix, digits: digits, year: Boolean(v.year) };
                    const next = S.previewNumber(v.kind, S.s.settings.numbering[v.kind]);
                    return { headline: 'Numbering for ' + (DOCS.find(function (d) { return d[0] === v.kind; })[1]).toLowerCase() + 's saved', changes: [ch('The next number will be', old, next)], notes: ['Create one in its module to see ' + next + ' appear.'] };
                },
                records: function () { return G.table('Your numbering', [G.col('doc', 'Document'), G.col('next', 'Next number')], DOCS.map(function (d) { return { doc: d[1], next: S.previewNumber(d[0], S.s.settings.numbering[d[0]] || { year: !['EMP', 'BOM'].includes(d[0]) }) }; })); },
            },
            {
                id: 'adm-role', title: 'Create a role', short: 'What a kind of person can do', perm: 'core.role.manage', open: { url: '/administration/roles/', label: 'Open Roles' },
                what: 'A role is a bundle of permissions, such as "Buyer" or "Store keeper". Tick what the role can do in each module you have. People with the role see only the menus that go with it; everything else stays hidden.',
                after: ['The role appears in the Roles list and can be given to any user.', 'You see exactly which menus a person with this role would get.', 'Standard roles for each module can also be added in one click on the Roles page.'],
                fields: function () { return [{ name: 'name', label: 'Role name', type: 'text', required: true, col: 5, eg: 'Buyer' }, { name: 'description', label: 'What it is for', type: 'text', col: 7, eg: 'Raises requests and orders, cannot approve' }, { type: 'heading', label: 'What this role can do' }, { name: 'perms', label: 'Permissions', type: 'checklist', options: roleOptions(), eg: function () { return roleOptions().filter(function (o) { return /\.(view|manage)$/.test(o.value); }).slice(0, 4).map(function (o) { return o.value; }); } }]; },
                action: 'Create the role',
                run: function (S2, v) {
                    const perms = v.perms || [];
                    if (!perms.length) throw G.err('Tick at least one thing this role can do.');
                    if (S.s.roles.some(function (r) { return r.name.toLowerCase() === v.name.trim().toLowerCase(); }) || v.name.trim().toLowerCase() === 'administrator') throw G.err('A role called "' + v.name.trim() + '" already exists.');
                    const before = S.s.roles.length;
                    S.s.roles.push({ id: S.id('roles'), name: v.name.trim(), description: v.description || '', perms: perms });
                    const menus = menusFor(perms);
                    return { headline: 'Role "' + v.name.trim() + '" created with ' + perms.length + ' permissions', changes: [ch('Roles', before, before + 1)].concat(menus.length ? menus.map(function (m) { return 'Menu: ' + m; }) : ['No module menus: only the general pages.']) };
                },
                records: function () { return G.table('Roles', [G.col('name', 'Role'), G.col('desc', 'For'), G.col('n', 'Permissions', 'end'), G.col('users', 'People', 'end')], [{ name: 'Administrator', desc: 'Full access to everything', n: 'All', users: S.s.users.filter(function (u) { return u.role === 'Administrator'; }).length }].concat(S.s.roles.map(function (r) { return { name: r.name, desc: r.description, n: r.perms.length, users: S.s.users.filter(function (u) { return u.role === r.name; }).length }; }))); },
            },
            {
                id: 'adm-user', title: 'Add a user', short: 'Invite a colleague', perm: 'core.user.manage', open: { url: '/users/', label: 'Open Users' },
                what: 'A user is a person who can sign in. Give them a role and, if you use branches, the branch they work in. Your plan has no per-user fee, so add as many people as you need.',
                after: ['An invitation with a sign-in link goes to their email.', 'They see only the menus their role allows, and only their branch\'s data if you limit them.', 'Everything they do is recorded in the audit log.'],
                fields: function () { return [{ name: 'name', label: 'Full name', type: 'text', required: true, col: 4, eg: 'Hetal Shah' }, { name: 'email', label: 'Email', type: 'email', required: true, col: 4, eg: 'hetal@example.com' }, { name: 'role', label: 'Role', type: 'select', required: true, col: 2, options: allRoles(), eg: 'last' }, { name: 'branch', label: 'Branch', type: 'select', col: 2, options: S.opts('branches', function (b) { return b.name; }), eg: 'first' }]; },
                action: 'Add the user',
                run: function (S2, v) {
                    const email = v.email.trim().toLowerCase();
                    if (S.s.users.some(function (u) { return u.email === email; })) throw G.err('There is already a user with the email ' + email + '.');
                    const before = S.s.users.length;
                    S.s.users.push({ id: S.id('users'), name: v.name.trim(), email: email, role: v.role, branch: v.branch });
                    const role = S.s.roles.find(function (r) { return r.name === v.role; });
                    const menus = role ? menusFor(role.perms) : ['Everything: this is an administrator.'];
                    return { headline: v.name.trim() + ' can now sign in as ' + v.role, changes: [ch('Users', before, before + 1), 'An invitation was sent to ' + email + '.'].concat(menus.map(function (m) { return 'They see: ' + m; })) };
                },
                records: function () { return G.table('Users', [G.col('name', 'Name'), G.col('email', 'Email'), G.col('role', 'Role'), G.col('branch', 'Branch')], S.s.users.map(function (u) { return { name: u.name, email: u.email, role: u.role, branch: G.name('branches', u.branch) }; })); },
            },
            {
                id: 'adm-workflow', title: 'Require approval for big orders', short: 'An approval workflow', perm: 'core.workflow.manage', open: { url: '/administration/workflows/', label: 'Open Approval workflows' },
                what: 'A workflow says that documents above a certain amount need sign-off from a named person before they can go ahead. Set one here, then go to Procurement and try to approve a large order: you will be stopped until the right person signs.',
                after: ['Purchase orders at or above the limit can only be approved by the person you name.', 'Smaller orders carry on as before.', 'Every approval, and who gave it, is recorded.'],
                fields: function () { const a = S.s.settings.approval; return [{ name: 'on', label: 'Turn the workflow on', type: 'checkbox', col: 12, value: a.on, eg: true }, { name: 'limit', label: 'Orders of this amount or more', type: 'number', required: true, col: 5, value: a.threshold, eg: 100000 }, { name: 'who', label: 'Must be approved by', type: 'select', required: true, col: 7, options: [{ value: 'Director', label: 'Director' }, { value: 'Finance manager', label: 'Finance manager' }].concat(S.s.roles.map(function (r) { return { value: r.name, label: r.name }; })), value: a.approver, eg: 'Director' }]; },
                action: 'Save the workflow',
                run: function (S2, v) {
                    if (!(v.limit > 0)) throw G.err('The amount must be more than zero.');
                    const was = S.s.settings.approval.on ? 'On at ' + S.money(S.s.settings.approval.threshold, 0) : 'Off';
                    S.s.settings.approval = { on: Boolean(v.on), threshold: v.limit, approver: v.who };
                    return { headline: v.on ? 'Purchase orders from ' + S.money(v.limit, 0) + ' now need ' + v.who : 'The approval workflow is off', changes: [ch('Workflow', was, v.on ? 'On at ' + S.money(v.limit, 0) + ' by ' + v.who : 'Off')], notes: [G.enabled('procurement') ? 'Go to Procurement, create an order above ' + S.money(v.limit, 0) + ' and try to approve it as the buyer.' : 'Your plan has no Procurement module, so there are no purchase orders to protect yet. Other approvals work the same way.'] };
                },
                records: function () { const a = S.s.settings.approval; return G.table('Approval workflow', [G.col('k', 'Rule'), G.col('v', 'Setting')], [{ k: 'Purchase orders', v: a.on ? 'From ' + S.money(a.threshold, 0) + ', approved by ' + a.approver : 'No approval needed' }]); },
            },
            {
                id: 'adm-brand', title: 'Brand the workspace', short: 'Your colour, live', perm: 'core.settings.manage', open: { url: '/settings/', label: 'Open Company settings' },
                what: 'Choose your brand colour and the workspace takes it on: buttons, links, charts and printed documents. Pick one below and look at the buttons on this page. Clearing the sandbox puts the original colour back.',
                after: ['Buttons, active menu items and charts switch to your colour straight away.', 'Printed documents and PDFs use it for their headings and totals.', 'The change belongs to the company, so everyone sees it.'],
                fields: function () { return [{ name: 'color', label: 'Brand colour', type: 'select', required: true, col: 6, options: [{ value: '#0E6B6B', label: 'Teal' }, { value: '#3F51B5', label: 'Indigo' }, { value: '#C0392B', label: 'Crimson' }, { value: '#2E7D32', label: 'Forest green' }, { value: '#455A64', label: 'Slate' }, { value: '#8E44AD', label: 'Plum' }], value: S.s.settings.brand.color || '#0E6B6B', eg: '#3F51B5' }]; },
                action: 'Apply the colour',
                run: function (S2, v) {
                    const was = S.s.settings.brand.color || '#0E6B6B';
                    S.s.settings.brand.color = v.color;
                    return { headline: 'The workspace now uses ' + v.color, changes: [ch('Brand colour', was, v.color)], notes: ['Only this browser tab shows the new colour. Nothing is saved to the company.'] };
                },
                records: function () { return G.table('Branding', [G.col('k', 'Setting'), G.col('v', 'Value')], [{ k: 'Brand colour', v: S.s.settings.brand.color || '#0E6B6B (default)' }]); },
            },
            {
                id: 'adm-task', title: 'Give someone a task', short: 'Tasks about real records', perm: 'core.task.create', open: { url: '/tasks/', label: 'Open Tasks' },
                what: 'A task is a to-do given to a person, optionally about a particular record such as a late invoice or an order. It shows in their list and reminds them when it is due.',
                after: ['The task appears in the assignee\'s Tasks list and in their dashboard when it falls due.', 'A linked record is one click away from the task, and the task can be found from the record.'],
                fields: function () {
                    const links = S.s.orders.map(function (o) { return { value: 'PO:' + o.id, label: o.no }; }).concat(S.s.sorders.map(function (o) { return { value: 'SO:' + o.id, label: o.no }; }), S.s.invoices.map(function (i) { return { value: 'INV:' + i.id, label: i.no }; }));
                    return [{ name: 'title', label: 'What needs doing', type: 'text', required: true, col: 8, eg: 'Chase payment on the latest invoice' }, { name: 'priority', label: 'Priority', type: 'select', required: true, col: 4, options: ['Normal', 'High', 'Urgent'].map(function (p) { return { value: p, label: p }; }), eg: 'High' }, { name: 'who', label: 'Give it to', type: 'select', required: true, col: 4, options: [{ value: 'You', label: 'You' }].concat(S.s.users.map(function (u) { return { value: u.name, label: u.name }; })), eg: 'first' }, { name: 'link', label: 'About (optional)', type: 'select', col: 4, options: links, eg: 'last' }, { name: 'due', label: 'Due', type: 'date', col: 4, eg: function () { return S.today(3); } }];
                },
                action: 'Create the task',
                run: function (S2, v) {
                    const before = S.s.tasks.length;
                    const link = v.link ? { kind: v.link.split(':')[0], id: Number(v.link.split(':')[1]) } : null;
                    S.s.tasks.push({ id: S.id('tasks'), no: S.number('TSK'), title: v.title.trim(), priority: v.priority, who: v.who, due: v.due, link: link, status: 'To do' });
                    return { headline: 'Task for ' + v.who + ' created', changes: [ch('Open tasks', before, before + 1), v.link ? 'It is linked to ' + (S.find({ PO: 'orders', SO: 'sorders', INV: 'invoices' }[link.kind], link.id) || {}).no + '.' : 'It is not linked to a record.', v.due ? 'A reminder goes out on ' + S.date(v.due) + '.' : ''].filter(Boolean) };
                },
                records: function () { return G.table('Tasks', [G.col('no', 'Number'), G.col('title', 'Task'), G.col('who', 'Given to'), G.col('due', 'Due'), G.col('pri', 'Priority')], S.s.tasks.slice().reverse().map(function (t) { return { no: t.no, title: t.title, who: t.who, due: S.date(t.due), pri: G.badge(t.priority, t.priority === 'Normal' ? '' : t.priority === 'High' ? 'warning' : 'danger') }; })); },
            },
            {
                id: 'adm-audit', title: 'Check the audit log', short: 'Who did what, and when', perm: 'core.audit.view', open: { url: '/administration/audit/', label: 'Open Audit log' },
                what: 'Every change is written to the audit log with who made it and when, and entries cannot be edited or removed. Everything you have done in this guide is listed here, newest first.',
                after: ['Nothing changes: the log is read-only.', 'In the real system you can filter by person, record or date and open any entry to see exactly what changed.'],
                view: function () { return [G.table('What happened in this sandbox', [G.col('when', 'When'), G.col('who', 'Who'), G.col('action', 'What'), G.col('detail', 'Detail')], S.s.activity.map(function (a) { return { when: new Date(a.t).toLocaleTimeString(), who: a.who, action: a.action, detail: a.detail }; }), 'You have not done anything yet. Try a step in any module and come back.', 25)]; },
            },
        ],
    });
})(window.DRPGuide);
