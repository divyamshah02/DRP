let flowTable = null;

async function WorkflowsInit() {
    const canManage = DRP.can('core.workflow.manage');
    flowTable = new DRP.DataTable({
        el: '#workflows-table', url: DRP.ctx.urls.core_workflows, searchPlaceholder: 'Workflows', noSearch: true,
        toolbarActions: canManage ? [DRP.el('button', { type: 'button', class: 'btn btn-primary', onClick: function () { openFlowForm(null); } }, [DRP.icon('plus'), ' New workflow'])] : [],
        filters: [{ key: 'active', label: 'All statuses', options: [{ value: 'true', label: 'Active' }, { value: 'false', label: 'Switched off' }] }],
        columns: [
            { key: 'name', label: 'Workflow', render: function (f) { return DRP.el('span', { class: 'drp-cell-title', text: f.name }); } },
            { key: 'doc_type_label', label: 'Applies to', render: function (f) {
                return DRP.el('div', {}, [DRP.el('span', { text: f.doc_type_label }), f.min_amount !== null ? DRP.el('span', { class: 'drp-cell-sub', text: 'From ' + DRP.fmt.money(f.min_amount) }) : DRP.el('span', { class: 'drp-cell-sub', text: 'Every one' })]);
            } },
            { key: 'steps', label: 'Approvers, in order', render: function (f) {
                return DRP.el('ol', { class: 'drp-flow-steps' }, f.steps.map(function (s) { return DRP.el('li', {}, [s.label, ' ', DRP.el('span', { class: 'text-muted small', text: s.kind === 'role' ? 'role' : 'person' })]); }));
            } },
            { key: 'allow_self_approval', label: 'Requester can approve', render: function (f) { return f.allow_self_approval ? 'Yes' : 'No'; } },
            { key: 'active', label: 'Status', render: function (f) { return f.active ? DRP.badge('Active', 'success') : DRP.badge('Switched off'); } },
        ],
        actions: function (row) {
            return [
                { label: 'Edit workflow', icon: 'edit', hidden: !canManage, onClick: openFlowForm },
                { label: 'Switch off', icon: 'ban', danger: true, hidden: !canManage || !row.active, onClick: function () { setActive(row, false); } },
                { label: 'Switch on', icon: 'rotate-ccw', hidden: !canManage || row.active, onClick: function () { setActive(row, true); } },
            ];
        },
        empty: { title: 'No approval workflows yet', text: 'Add one to make purchase orders, bills, payroll and more need sign-off before they go ahead.',
                 actionLabel: canManage ? 'New workflow' : null, onAction: function () { openFlowForm(null); } },
    });
}

async function setActive(flow, active) {
    const [ok, result] = await DRP.request('PUT', DRP.ctx.urls.core_workflows + flow.id + '/', { active: active });
    if (ok) { DRP.toast(active ? 'Workflow switched on.' : 'Workflow switched off.'); flowTable.reload(); } else { DRP.toast(DRP.errorText(result), 'danger'); }
}

async function openFlowForm(flow) {
    const editing = flow !== null;
    const [ok, result] = await DRP.request('GET', DRP.ctx.urls.core_workflows + 'options/');
    if (!ok) { DRP.toast(DRP.errorText(result), 'danger'); return; }
    const options = result.data;
    const approvers = options.roles.map(function (r) { return { value: 'role:' + r.value, label: 'Anyone with the role ' + r.label }; })
        .concat(options.people.map(function (p) { return { value: 'user:' + p.value, label: 'Only ' + p.label }; }));
    const steps = editing ? flow.steps : [];
    const values = editing ? { name: flow.name, doc_type: flow.doc_type, min_amount: flow.min_amount !== null ? Number(flow.min_amount) : null, allow_self_approval: flow.allow_self_approval } : {};
    for (let i = 0; i < 5; i++) values['step' + i] = steps[i] ? (steps[i].role ? 'role:' + steps[i].role : 'user:' + steps[i].user) : '';
    const fields = [
        { name: 'name', label: 'Name', type: 'text', required: true, maxlength: 120, col: 12, placeholder: 'Large purchase orders' },
        { name: 'doc_type', label: 'Applies to', type: 'select', options: options.types.map(function (t) { return { value: t.key, label: t.label + ' (' + t.action + ')' }; }), required: true, col: 6, disabled: editing },
        { name: 'min_amount', label: 'Only from this amount', type: 'number', step: '0.01', min: '0', col: 6, help: 'Leave empty for every document. Only documents with an amount can have one.' },
        { type: 'heading', label: 'Who approves, in order' },
    ];
    for (let i = 0; i < 5; i++) {
        fields.push({ name: 'step' + i, label: 'Step ' + (i + 1) + (i === 0 ? '' : ' (optional)'), type: 'select', options: approvers, required: i === 0, col: 12 });
    }
    fields.push({ name: 'allow_self_approval', label: 'The person who asked may also approve', type: 'checkbox', col: 12 });
    DRP.openForm({
        title: editing ? 'Edit ' + flow.name : 'New approval workflow', submitText: editing ? 'Save changes' : 'Create workflow', size: 'lg', values: values, fields: fields,
        onSubmit: function (body) {
            const payload = { name: body.name, min_amount: body.min_amount, allow_self_approval: Boolean(body.allow_self_approval), steps: [] };
            if (!editing) payload.doc_type = body.doc_type;
            for (let i = 0; i < 5; i++) {
                const choice = body['step' + i];
                if (!choice) continue;
                const parts = choice.split(':');
                payload.steps.push(parts[0] === 'role' ? { role_id: Number(parts[1]) } : { user_id: Number(parts[1]) });
            }
            return editing ? DRP.request('PUT', DRP.ctx.urls.core_workflows + flow.id + '/', payload) : DRP.request('POST', DRP.ctx.urls.core_workflows, payload);
        },
        onSuccess: function () { DRP.toast(editing ? 'Workflow updated.' : 'Workflow created.'); flowTable.reload(); },
    });
}
