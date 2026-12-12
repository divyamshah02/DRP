// Tasks: a list of what is on your plate, and a page per task with the records it is about, files, and a conversation.
const PRIORITY_TONE = { low: null, normal: 'primary', high: 'warning', urgent: 'danger' };
const STATUS_TONE = { open: null, in_progress: 'primary', done: 'success', cancelled: null };
let taskMeta = null;

async function loadTaskMeta() {
    if (taskMeta) return taskMeta;
    const [ok, result] = await DRP.request('GET', DRP.ctx.urls.core_tasks + 'meta/');
    taskMeta = ok ? result.data : { people: [], link_types: [], priorities: [], statuses: [], can_create: false, can_manage: false };
    return taskMeta;
}

function dueText(task) {
    if (!task.due_date) return DRP.el('span', { class: 'text-muted', text: 'No date' });
    return DRP.el('span', { class: task.overdue ? 'text-danger fw-semibold' : '', text: DRP.fmt.date(task.due_date) + (task.overdue ? ' · overdue' : '') });
}

// ---- Link picker: choose a kind of record, search it, collect what the task is about --------------------
function LinkPicker(types, initial) {
    const chosen = new Map((initial || []).map(function (l) { return [l.type + ':' + l.id, l]; }));
    const type = DRP.el('select', { class: 'form-select', 'aria-label': 'Kind of record' }, [DRP.el('option', { value: '', text: 'Kind of record' })].concat(types.map(function (t) { return DRP.el('option', { value: t.type, text: t.label }); })));
    const text = DRP.el('input', { type: 'search', class: 'form-control', placeholder: 'Search by number or name', 'aria-label': 'Search records', autocomplete: 'off' });
    const results = DRP.el('div', { class: 'list-group mt-2' });
    const chips = DRP.el('div', { class: 'd-flex flex-wrap gap-2 mt-2' });
    let timer = null;

    function drawChips() {
        chips.replaceChildren(...Array.from(chosen.values()).map(function (l) {
            return DRP.el('span', { class: 'drp-badge drp-badge-primary d-inline-flex align-items-center gap-1' }, [
                (l.kind || '') + ' ' + l.label,
                DRP.el('button', { type: 'button', class: 'btn-close btn-close-sm ms-1', 'aria-label': 'Remove ' + l.label, onClick: function () { chosen.delete(l.type + ':' + l.id); drawChips(); } }),
            ]);
        }));
    }
    async function search() {
        results.replaceChildren();
        if (!type.value) return;
        const [ok, result] = await DRP.request('GET', DRP.url(DRP.ctx.urls.core_tasks + 'link-search/', { type: type.value, q: text.value }));
        if (!ok) { results.append(DRP.el('div', { class: 'text-danger small', text: DRP.errorText(result) })); return; }
        const kind = types.find(function (t) { return t.type === type.value; }).label;
        if (!result.data.results.length) results.append(DRP.el('div', { class: 'text-muted small', text: 'Nothing found.' }));
        result.data.results.forEach(function (r) {
            results.append(DRP.el('button', { type: 'button', class: 'list-group-item list-group-item-action py-1', onClick: function () {
                chosen.set(type.value + ':' + r.id, { type: type.value, id: r.id, label: r.label, kind: kind });
                drawChips();
                results.replaceChildren();               // done with this search, so the list gets out of the way
                text.value = '';
                text.focus();
            } }, r.label));
        });
    }
    type.addEventListener('change', search);
    text.addEventListener('input', function () { clearTimeout(timer); timer = setTimeout(search, 250); });
    drawChips();
    return {
        node: DRP.el('div', {}, [DRP.el('div', { class: 'row g-2' }, [DRP.el('div', { class: 'col-md-5' }, type), DRP.el('div', { class: 'col-md-7' }, text)]), results, chips]),
        links: function () { return Array.from(chosen.values()).map(function (l) { return { type: l.type, id: l.id }; }); },
    };
}

// ---- Create or edit -----------------------------------------------------------------------------------
async function openTaskForm(task, onDone) {
    const meta = await loadTaskMeta();
    const editing = Boolean(task);
    const picker = editing ? null : LinkPicker(meta.link_types, []);
    DRP.openForm({
        title: editing ? 'Edit ' + task.number : 'New task', submitText: editing ? 'Save changes' : 'Create task', size: 'lg',
        values: editing ? { title: task.title, description: task.description, priority: task.priority, due_date: task.due_date, assignee_ids: task.assignees.map(function (a) { return a.id; }) }
            : { priority: 'normal', assignee_ids: [DRP.ctx.user.id] },
        fields: [
            { name: 'title', label: 'What needs doing', type: 'text', required: true, maxlength: 200, col: 12 },
            { name: 'description', label: 'Details', type: 'textarea', maxlength: 5000, col: 12 },
            { name: 'priority', label: 'Priority', type: 'select', required: true, col: 6, placeholder: 'Choose', options: meta.priorities },
            { name: 'due_date', label: 'Due date', type: 'date', col: 6 },
            { name: 'assignee_ids', label: 'Give it to', type: 'multiselect', col: 12, placeholder: 'Search people', options: meta.people.map(function (p) { return { value: p.id, label: p.name }; }) },
        ].concat(editing ? [] : [
            { type: 'heading', label: 'Records this is about (optional)' },
            { type: 'content', render: function () { return picker.node; } },
        ]),
        onSubmit: function (body) {
            const payload = Object.assign({}, body);
            if (picker) payload.links = picker.links();
            return editing ? DRP.request('PUT', DRP.ctx.urls.core_tasks + task.id + '/', payload) : DRP.request('POST', DRP.ctx.urls.core_tasks, payload);
        },
        onSuccess: function (result) { DRP.toast(editing ? 'Task saved.' : 'Task created.'); onDone(result.data); },
    });
}

// ---- The list ---------------------------------------------------------------------------------------------
async function TasksInit() {
    const meta = await loadTaskMeta();
    const addBtn = meta.can_create ? DRP.el('button', { type: 'button', class: 'btn btn-primary', onClick: function () { openTaskForm(null, function (t) { window.location.href = window.location.pathname + t.id + '/'; }); } }, [DRP.icon('plus'), ' New task']) : null;
    const table = new DRP.DataTable({
        el: '#tasks-table', url: DRP.ctx.urls.core_tasks, searchPlaceholder: 'Search tasks or records', pageSize: 20,
        toolbarActions: addBtn ? [addBtn] : [],
        filters: [
            { key: 'scope', label: 'Given to me', options: [{ value: 'created', label: 'Made by me' }, { value: 'all', label: meta.can_manage ? 'Every task' : 'Everything I am part of' }] },
            { key: 'status', label: 'To do and in progress', options: [{ value: 'done', label: 'Done' }, { value: 'cancelled', label: 'Cancelled' }, { value: 'open,in_progress,done,cancelled', label: 'Any status' }] },
            { key: 'priority', label: 'Any priority', options: meta.priorities },
            { key: 'overdue', label: 'Any due date', options: [{ value: 'true', label: 'Overdue only' }] },
        ],
        columns: [
            { key: 'title', label: 'Task', render: function (t) {
                return DRP.el('div', {}, [DRP.docLink(t.title, window.location.pathname + t.id + '/'), DRP.el('div', { class: 'small text-muted', text: t.number + (t.link_count ? ' · ' + t.link_count + ' record' + (t.link_count > 1 ? 's' : '') : '') })]);
            }, export: function (t) { return t.title; } },
            { key: 'priority', label: 'Priority', render: function (t) { return DRP.badge(t.priority_label, PRIORITY_TONE[t.priority]); }, export: function (t) { return t.priority_label; } },
            { key: 'status', label: 'Status', render: function (t) { return DRP.badge(t.status_label, STATUS_TONE[t.status]); }, export: function (t) { return t.status_label; } },
            { key: 'due_date', label: 'Due', render: dueText, export: function (t) { return t.due_date || ''; } },
            { key: 'assignees', label: 'Given to', render: function (t) { return t.assignees.map(function (a) { return a.name; }).join(', '); } },
            { key: 'created_by_name', label: 'Made by' },
        ],
        empty: { title: 'No tasks here', text: 'Tasks you are given, or make for others, show up in this list.', actionLabel: meta.can_create ? 'New task' : null, onAction: function () { addBtn.click(); } },
    });
    return table;
}

// ---- One task ---------------------------------------------------------------------------------------------
let currentTask = null;

async function TaskDetailInit(taskId) {
    const root = document.getElementById('task-root');
    const [ok, result] = await DRP.request('GET', DRP.ctx.urls.core_tasks + taskId + '/');
    if (!ok) { root.replaceChildren(DRP.el('div', { class: 'alert alert-danger', text: DRP.errorText(result, 'This task could not be found.') })); return; }
    currentTask = result.data;
    renderTask(root);
}

async function moveTask(status) {
    const [ok, result] = await DRP.request('POST', DRP.ctx.urls.core_tasks + currentTask.id + '/status/', { status: status });
    if (!ok) { DRP.toast(DRP.errorText(result), 'danger'); return; }
    currentTask = result.data;
    renderTask(document.getElementById('task-root'));
}

function renderTask(root) {
    const t = currentTask;
    const meta = taskMeta;
    const NEXT = { in_progress: ['Start', 'play'], done: ['Mark done', 'check'], open: [t.status === 'in_progress' ? 'Back to to do' : 'Reopen', 'rotate-ccw'], cancelled: ['Cancel task', 'x'] };
    const actions = t.next_statuses.map(function (n) {
        const label = NEXT[n.status] || [n.label, 'check'];
        return DRP.el('button', { type: 'button', class: 'btn ' + (n.status === 'done' ? 'btn-primary' : n.status === 'cancelled' ? 'btn-outline-danger' : 'btn-outline-secondary'), onClick: function () { moveTask(n.status); } }, [DRP.icon(label[1]), ' ' + label[0]]);
    });
    if (t.can_edit) actions.push(DRP.el('button', { type: 'button', class: 'btn btn-outline-secondary', onClick: function () { openTaskForm(t, function () { TaskDetailInit(t.id); }); } }, [DRP.icon('edit'), ' Edit']));

    const facts = DRP.el('dl', { class: 'drp-facts' }, [
        ['Priority', DRP.badge(t.priority_label, PRIORITY_TONE[t.priority])], ['Status', DRP.badge(t.status_label, STATUS_TONE[t.status])],
        ['Due', dueText(t)], ['Made by', t.created_by_name],
        ['Given to', t.assignees.map(function (a) { return a.name; }).join(', ')],
        ['Finished', t.completed_at ? DRP.fmt.datetime(t.completed_at) + ' by ' + t.completed_by_name : ''],
    ].filter(function (p) { return p[1] !== ''; }).map(function (pair) { return DRP.el('div', {}, [DRP.el('dt', { text: pair[0] }), DRP.el('dd', {}, pair[1])]); }));

    const links = DRP.el('section', { class: 'card' }, DRP.el('div', { class: 'card-body' }, [
        DRP.el('div', { class: 'd-flex justify-content-between align-items-center mb-2' }, [
            DRP.el('h2', { class: 'h6 mb-0', text: 'What it is about' }),
            t.can_edit && meta.link_types.length ? DRP.el('button', { type: 'button', class: 'btn btn-sm btn-outline-secondary', onClick: openAddLink }, [DRP.icon('plus'), ' Link a record']) : null,
        ]),
        t.links.length ? DRP.el('ul', { class: 'list-unstyled mb-0 d-flex flex-column gap-2' }, t.links.map(function (l) {
            return DRP.el('li', { class: 'd-flex justify-content-between align-items-center gap-2' }, [
                DRP.el('span', {}, [DRP.el('span', { class: 'text-muted small me-2', text: l.kind }), DRP.docLink(l.label, l.url)]),
                t.can_edit ? DRP.el('button', { type: 'button', class: 'btn btn-icon', 'aria-label': 'Remove link to ' + l.label, onClick: function () { removeLink(l); } }, DRP.icon('x')) : null,
            ]);
        })) : DRP.el('p', { class: 'text-muted small mb-0', text: 'Not linked to any record.' }),
    ]));

    const thread = DRP.el('section', { class: 'card' }, DRP.el('div', { class: 'card-body' }, [
        DRP.el('h2', { class: 'h6', text: 'Conversation' }),
        t.comments.length ? DRP.el('div', { class: 'd-flex flex-column gap-3 mb-3' }, t.comments.map(function (c) {
            return DRP.el('div', {}, [DRP.el('div', { class: 'small' }, [DRP.el('strong', { text: c.user_name }), DRP.el('span', { class: 'text-muted ms-2', text: DRP.fmt.datetime(c.created_at) })]), DRP.el('div', { text: c.body, style: 'white-space:pre-wrap' })]);
        })) : DRP.el('p', { class: 'text-muted small', text: 'No comments yet.' }),
        commentBox(),
    ]));

    const attachments = DRP.el('div', { id: 'task-attachments' });
    root.replaceChildren(
        DRP.el('a', { class: 'small text-muted d-inline-flex align-items-center gap-1 mb-2', href: document.getElementById('task-back').dataset.href }, [DRP.icon('arrow-left'), ' Tasks']),
        DRP.el('div', { class: 'drp-page-header' }, [
            DRP.el('div', {}, [DRP.el('span', { class: 'drp-eyebrow', text: t.number }), DRP.el('h1', { text: t.title })]),
            DRP.el('div', { class: 'd-flex gap-2 flex-wrap' }, actions),
        ]),
        DRP.el('div', { class: 'card mb-3' }, DRP.el('div', { class: 'card-body' }, [facts, t.description ? DRP.el('p', { class: 'mb-0 mt-3', style: 'white-space:pre-wrap', text: t.description }) : null])),
        DRP.el('div', { class: 'd-flex flex-column gap-3' }, [links, attachments, thread]));
    DRP.attachments(attachments, { type: 'core-api/tasks', id: t.id, label: t.number });
}

function commentBox() {
    const area = DRP.el('textarea', { class: 'form-control', rows: 2, maxlength: 1000, placeholder: 'Write a comment', 'aria-label': 'Comment' });
    const button = DRP.el('button', { type: 'button', class: 'btn btn-primary mt-2', onClick: async function () {
        if (!area.value.trim()) return;
        button.disabled = true;
        const [ok, result] = await DRP.request('POST', DRP.ctx.urls.core_tasks + currentTask.id + '/comments/', { body: area.value });
        button.disabled = false;
        if (!ok) { DRP.toast(DRP.errorText(result), 'danger'); return; }
        currentTask = result.data;
        renderTask(document.getElementById('task-root'));
    } }, 'Comment');
    return DRP.el('div', {}, [area, button]);
}

function openAddLink() {
    const picker = LinkPicker(taskMeta.link_types, []);
    DRP.openForm({
        title: 'Link records to ' + currentTask.number, submitText: 'Add links', size: 'lg',
        fields: [{ type: 'content', render: function () { return picker.node; } }],
        onSubmit: async function () {
            const chosen = picker.links();
            if (!chosen.length) return [false, { error: 'Pick at least one record from the list.' }];
            let last = null;
            for (const link of chosen) {
                const [ok, result] = await DRP.request('POST', DRP.ctx.urls.core_tasks + currentTask.id + '/links/', link);
                if (!ok) return [false, result];
                last = result;
            }
            return [true, last];
        },
        onSuccess: function (result) { currentTask = result.data; renderTask(document.getElementById('task-root')); },
    });
}

async function removeLink(link) {
    const [ok, result] = await DRP.request('DELETE', DRP.ctx.urls.core_tasks + currentTask.id + '/links/' + link.id + '/');
    if (!ok) { DRP.toast(DRP.errorText(result), 'danger'); return; }
    currentTask = result.data;
    renderTask(document.getElementById('task-root'));
}
