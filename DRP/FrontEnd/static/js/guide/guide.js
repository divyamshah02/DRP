// Guide page: tabs for the modules in the plan, a step list, and a card per step with a real form.
// Step definitions live in steps_*.js and register themselves with DRPGuide.addModule().
//
// A step is:
//   { id, title, short, what, after: [..], perm, open: { url, label },
//     needs: [{ ok(S) -> bool, text, go: 'step-id' }], when(): show only when true,
//     fields(S) -> [field specs for DRP.Fields, each may carry eg: example value | 'first' | 'last'],
//     action: 'Button label', run(S, values) -> { headline, changes: [string | {label, from, to, fmt, unit}], notes: [string] },
//     records(S) -> table, view(S) -> [tables]  (a view step has no form) }
// A table is { title, columns: [{ key, label, align }], rows: [{ key: text | { text, kind } }], empty }.
(function (G) {
    const registry = G.registry;
    const S = G.S;
    const ui = { tab: 'overview', step: null, results: {}, prefill: {}, present: false };

    G.enabled = function (key) {
        if (key === 'admin' || key === 'core') return true;
        return DRP.ctx.is_platform_admin ? true : DRP.hasModule(key);
    };

    function modules() { return registry.filter(function (m) { return G.enabled(m.key); }).sort(function (a, b) { return a.order - b.order; }); }
    function stepsOf(module) { return module.steps.filter(function (s) { return !s.when || s.when(); }); }
    function moduleByKey(key) { return modules().find(function (m) { return m.key === key; }); }
    function progress(module) { const steps = stepsOf(module); return { done: steps.filter(function (s) { return S.s.done[s.id]; }).length, total: steps.length }; }
    function canDo(code) { return !code || DRP.ctx.is_platform_admin || DRP.can(code); }

    // ---- Start up and routing -----------------------------------------------------------
    window.GuideInit = function () {
        S.load();
        // The sandbox belongs to whoever is signed in. Someone else on the same browser tab starts clean.
        if (S.s.owner !== DRP.ctx.user.id) { S.reset(); S.s.owner = DRP.ctx.user.id; S.save(); }
        S.applyBrand();
        document.getElementById('gd-sample').addEventListener('click', function () {
            S.seedSample();
            DRP.toast('Sample items, vendors, customers and people are ready to use.');
            refresh();
        });
        document.getElementById('gd-clear').addEventListener('click', clearSandbox);
        document.getElementById('gd-present').addEventListener('click', function () { setPresent(!ui.present); });
        document.getElementById('gd-exit').addEventListener('click', function () { setPresent(false); });
        document.addEventListener('keydown', function (event) { if (event.key === 'Escape' && ui.present) setPresent(false); });
        window.addEventListener('hashchange', function () {
            route();
            renderAll();
            const tabs = document.getElementById('gd-tabs');
            if (tabs && tabs.getBoundingClientRect().top < 0) tabs.scrollIntoView({ block: 'start' });
        });
        route();
        renderAll();
    };

    function route() {
        const parts = window.location.hash.replace('#', '').split('/');
        const known = parts[0] === 'overview' || moduleByKey(parts[0]);
        ui.tab = known ? parts[0] : 'overview';
        ui.step = parts[1] || null;
    }

    function go(tab, step) {
        const hash = '#' + tab + (step ? '/' + step : '');
        if (window.location.hash === hash) { route(); renderAll(); } else window.location.hash = hash;
    }

    function setPresent(on) {
        ui.present = on;
        if (on) document.documentElement.setAttribute('data-present', '1'); else document.documentElement.removeAttribute('data-present');
        const button = document.getElementById('gd-present');
        button.setAttribute('aria-pressed', on ? 'true' : 'false');
        button.querySelector('span').textContent = on ? 'Leave presentation mode' : 'Presentation mode';
        document.getElementById('gd-exit').hidden = !on;
    }

    async function clearSandbox() {
        const ok = await DRP.confirm({ title: 'Clear the sandbox?', message: 'Everything you practised with here is removed: items, stock, orders, invoices and settings. You can start again straight away.', confirmText: 'Clear it', danger: true });
        if (!ok) return;
        S.reset();
        ui.results = {};
        ui.prefill = {};
        if (typeof drpSetBrand === 'function') window.location.reload(); else refresh();
        DRP.toast('The sandbox is empty again.');
    }

    function refresh() { S.save(); renderAll(); }

    function renderAll() { renderCounters(); renderTabs(); renderBody(); }

    // ---- Counters and tabs ----------------------------------------------------------------
    function renderCounters() {
        const units = S.s.items.reduce(function (t, i) { return t + S.onHand(i.id); }, 0);
        const chips = [['Items', S.s.items.length], ['Units in stock', S.qty(units)], ['Orders', S.s.orders.length + S.s.sorders.length], ['Invoices', S.s.invoices.length]];
        document.getElementById('gd-counters').replaceChildren(...chips.map(function (c) { return DRP.el('span', { class: 'gd-counter' }, [DRP.el('strong', { text: String(c[1]) }), ' ' + c[0]]); }));
    }

    function renderTabs() {
        const tabs = [{ key: 'overview', name: 'Overview', icon: 'home' }].concat(modules().map(function (m) { return { key: m.key, name: m.name, icon: m.icon, progress: progress(m) }; }));
        const nav = document.getElementById('gd-tabs');
        nav.replaceChildren(...tabs.map(function (tab) {
            const on = tab.key === ui.tab;
            return DRP.el('button', { type: 'button', role: 'tab', class: 'gd-tab' + (on ? ' is-on' : ''), 'aria-selected': on ? 'true' : 'false', tabindex: on ? '0' : '-1', onClick: function () { go(tab.key); } }, [
                DRP.icon(tab.icon), DRP.el('span', { text: tab.name }),
                tab.progress ? DRP.el('span', { class: 'gd-tab-count', title: tab.progress.done + ' of ' + tab.progress.total + ' steps tried', text: tab.progress.done + '/' + tab.progress.total }) : null]);
        }));
        nav.onkeydown = function (event) {
            const buttons = Array.from(nav.querySelectorAll('[role="tab"]'));
            const index = buttons.indexOf(document.activeElement);
            if (index < 0 || !['ArrowRight', 'ArrowLeft'].includes(event.key)) return;
            event.preventDefault();
            const next = buttons[(index + (event.key === 'ArrowRight' ? 1 : -1) + buttons.length) % buttons.length];
            next.click();
            requestAnimationFrame(function () { const active = nav.querySelector('[aria-selected="true"]'); if (active) active.focus(); });
        };
    }

    function renderBody() {
        const body = document.getElementById('gd-body');
        body.replaceChildren(ui.tab === 'overview' ? overview() : moduleView(moduleByKey(ui.tab)));
    }

    // ---- Overview ---------------------------------------------------------------------------
    function overview() {
        const mods = modules();
        const flow = ['inventory', 'procurement', 'production', 'sales', 'finance'].map(moduleByKey).filter(Boolean);
        const cards = mods.map(function (m) {
            const p = progress(m);
            return DRP.el('article', { class: 'gd-flow-card' }, [
                DRP.el('div', { class: 'gd-flow-icon' }, DRP.icon(m.icon)),
                DRP.el('h3', { text: m.name }),
                DRP.el('p', { text: m.tagline }),
                DRP.el('div', { class: 'gd-bar', role: 'img', 'aria-label': p.done + ' of ' + p.total + ' steps tried' }, DRP.el('span', { style: 'width:' + (p.total ? (100 * p.done / p.total) : 0) + '%' })),
                DRP.el('div', { class: 'd-flex justify-content-between align-items-center' }, [
                    DRP.el('span', { class: 'gd-muted', text: p.done + ' of ' + p.total + ' steps tried' }),
                    DRP.el('button', { type: 'button', class: 'btn btn-sm btn-primary', onClick: function () { go(m.key, stepsOf(m)[0].id); } }, ['Start ', DRP.icon('arrow-right')])]),
            ]);
        });
        const story = flow.length > 1 ? DRP.el('section', { class: 'gd-story', 'aria-labelledby': 'gd-story-title' }, [
            DRP.el('h2', { class: 'h6', id: 'gd-story-title', text: 'The whole story, in the order a business lives it' }),
            DRP.el('ol', { class: 'gd-story-line' }, flow.map(function (m, i) {
                return DRP.el('li', {}, DRP.el('button', { type: 'button', class: 'gd-story-node', onClick: function () { go(m.key, stepsOf(m)[0].id); } }, [
                    DRP.el('span', { class: 'gd-story-num', text: String(i + 1) }), DRP.icon(m.icon), DRP.el('strong', { text: m.story || m.name }), DRP.el('span', { text: m.storyText || m.tagline })]));
            })),
        ]) : null;
        return DRP.el('div', { class: 'd-flex flex-column gap-4' }, [
            DRP.el('section', { class: 'gd-quick', 'aria-label': 'How to use the guide' }, [
                quickStep('1', 'Load sample data', 'One click gives you items, vendors, customers and people to work with. Or add your own, step by step.'),
                quickStep('2', 'Pick a module', 'Each tab walks through a module in the order the work really happens.'),
                quickStep('3', 'Fill the form, press the button', 'Every step explains what it does and shows exactly what changed afterwards.'),
            ]),
            story,
            DRP.el('section', { 'aria-labelledby': 'gd-modules-title' }, [DRP.el('h2', { class: 'h6 mb-3', id: 'gd-modules-title', text: DRP.ctx.is_platform_admin ? 'Every module' : 'Your modules' }), DRP.el('div', { class: 'gd-flow-grid' }, cards)]),
        ]);
    }

    function quickStep(number, title, text) {
        return DRP.el('div', { class: 'gd-quick-step' }, [DRP.el('span', { class: 'gd-quick-num', text: number }), DRP.el('div', {}, [DRP.el('strong', { text: title }), DRP.el('p', { text: text })])]);
    }

    // ---- A module ------------------------------------------------------------------------------
    function moduleView(module) {
        const steps = stepsOf(module);
        const current = steps.find(function (s) { return s.id === ui.step; }) || steps[0];
        const p = progress(module);
        const header = DRP.el('header', { class: 'gd-module-head' }, [
            DRP.el('div', { class: 'gd-module-icon' }, DRP.icon(module.icon)),
            DRP.el('div', { class: 'gd-module-title' }, [DRP.el('h2', { text: module.name }), DRP.el('p', { text: typeof module.intro === 'function' ? module.intro() : module.intro })]),
            DRP.el('div', { class: 'gd-module-progress' }, [DRP.el('strong', { text: p.done + ' / ' + p.total }), DRP.el('span', { text: 'steps tried' }),
                DRP.el('div', { class: 'gd-bar' }, DRP.el('span', { style: 'width:' + (p.total ? (100 * p.done / p.total) : 0) + '%' }))]),
        ]);
        const stepper = DRP.el('nav', { class: 'gd-stepper', 'aria-label': module.name + ' steps' }, DRP.el('ol', {}, steps.map(function (step, index) {
            const done = Boolean(S.s.done[step.id]);
            const blocked = unmet(step).length > 0;
            return DRP.el('li', {}, DRP.el('button', { type: 'button', class: 'gd-stepper-item' + (step === current ? ' is-current' : '') + (done ? ' is-done' : '') + (blocked ? ' is-blocked' : ''),
                'aria-current': step === current ? 'step' : null, onClick: function () { go(module.key, step.id); } }, [
                DRP.el('span', { class: 'gd-stepper-dot' }, done ? DRP.icon('check') : (blocked ? DRP.icon('lock') : String(index + 1))),
                DRP.el('span', { class: 'gd-stepper-text' }, [DRP.el('strong', { text: step.title }), DRP.el('small', { text: step.short })]),
            ]));
        })));
        return DRP.el('div', { class: 'd-flex flex-column gap-3' }, [header, DRP.el('div', { class: 'gd-layout' }, [stepper, stepCard(module, steps, current)])]);
    }

    function unmet(step) { const list = typeof step.needs === 'function' ? step.needs() : (step.needs || []); return list.filter(function (n) { return !n.ok(S); }); }

    // ---- A step ---------------------------------------------------------------------------------
    function stepCard(module, steps, step) {
        const index = steps.indexOf(step);
        const card = DRP.el('article', { class: 'gd-step', 'aria-labelledby': 'gd-step-title' });
        const allowed = canDo(step.perm);
        card.append(DRP.el('div', { class: 'gd-step-head' }, [
            DRP.el('div', {}, [DRP.el('p', { class: 'gd-step-count', text: 'Step ' + (index + 1) + ' of ' + steps.length }), DRP.el('h3', { id: 'gd-step-title', text: step.title })]),
            DRP.el('div', { class: 'd-flex flex-wrap gap-2 align-items-center' }, [
                step.perm ? DRP.el('span', { class: 'gd-role ' + (allowed ? 'is-yes' : 'is-no'), title: step.perm }, [DRP.icon(allowed ? 'check-circle' : 'lock'), allowed ? ' Your role can do this' : ' Needs permission from your administrator']) : null,
                (step.open && !DRP.ctx.is_platform_admin && canDo(step.open.perm || step.perm)) ? DRP.el('a', { class: 'btn btn-sm btn-outline-secondary', href: step.open.url }, [step.open.label || 'Open in the app', ' ', DRP.icon('arrow-right')]) : null,
            ]),
        ]));

        card.append(DRP.el('div', { class: 'gd-explain' }, [
            DRP.el('div', {}, [DRP.el('h4', { text: 'What happens in this step' }), DRP.el('p', { text: step.what })]),
            DRP.el('div', {}, [DRP.el('h4', { text: 'What changes afterwards' }), DRP.el('ul', {}, (typeof step.after === 'function' ? step.after() : (step.after || [])).map(function (t) { return DRP.el('li', { text: t }); }))]),
        ]));

        const missing = unmet(step);
        if (step.view) {
            S.s.done[step.id] = true;
            S.save();
            card.append(DRP.el('div', { class: 'gd-tables' }, step.view(S).map(tableEl)));
        } else if (missing.length) {
            card.append(needsBox(module, missing));
        } else {
            card.append(formBox(module, steps, step));
        }

        const result = ui.results[step.id];
        if (result) card.append(resultBox(module, steps, index, result));
        if (step.records && !missing.length) card.append(DRP.el('div', { class: 'gd-tables' }, [tableEl(step.records(S))]));

        card.append(DRP.el('div', { class: 'gd-step-nav' }, [
            index > 0 ? DRP.el('button', { type: 'button', class: 'btn btn-outline-secondary', onClick: function () { go(module.key, steps[index - 1].id); } }, [DRP.icon('arrow-left'), ' ' + steps[index - 1].title]) : DRP.el('span'),
            index < steps.length - 1 ? DRP.el('button', { type: 'button', class: 'btn btn-outline-primary', onClick: function () { go(module.key, steps[index + 1].id); } }, ['Next: ' + steps[index + 1].title + ' ', DRP.icon('arrow-right')]) : DRP.el('span'),
        ]));
        return card;
    }

    function needsBox(module, missing) {
        return DRP.el('div', { class: 'gd-needs', role: 'status' }, [
            DRP.el('div', { class: 'gd-needs-icon' }, DRP.icon('lock')),
            DRP.el('div', {}, [DRP.el('strong', { text: 'Do this first' }), DRP.el('ul', {}, missing.map(function (n) { return DRP.el('li', { text: n.text }); }))]),
            DRP.el('div', { class: 'd-flex flex-wrap gap-2' }, [
                missing[0].go ? DRP.el('button', { type: 'button', class: 'btn btn-primary', onClick: function () { go(missing[0].module || module.key, missing[0].go); } }, ['Go to that step ', DRP.icon('arrow-right')]) : null,
                DRP.el('button', { type: 'button', class: 'btn btn-outline-secondary', onClick: function () { S.seedSample(); DRP.toast('Sample data loaded.'); refresh(); } }, 'Or load sample data'),
            ]),
        ]);
    }

    function exampleValue(field) {
        if (field.eg === undefined) return undefined;
        const value = typeof field.eg === 'function' ? field.eg(S) : field.eg;
        if (value === 'first' || value === 'last') {
            const options = field.options || [];
            if (!options.length) return undefined;
            return (value === 'first' ? options[0] : options[options.length - 1]).value;
        }
        return value;
    }

    function formBox(module, steps, step) {
        const specs = step.fields(S);
        const given = ui.prefill[step.id] || {};
        const hasExample = specs.some(function (f) { return f.eg !== undefined; });
        const fields = new DRP.Fields(specs, given);
        const error = DRP.el('div', { class: 'alert alert-danger d-none mb-3', role: 'alert' });
        const form = DRP.el('form', { class: 'gd-form', novalidate: true }, [
            error, fields.node,
            DRP.el('div', { class: 'gd-form-actions' }, [
                hasExample ? DRP.el('button', { type: 'button', class: 'btn btn-outline-secondary', onClick: function () {
                    const values = {};
                    specs.forEach(function (f) { const v = exampleValue(f); if (f.name && v !== undefined) values[f.name] = v; });
                    ui.prefill[step.id] = values;
                    renderBody();
                } }, [DRP.icon('play'), ' Fill in an example']) : DRP.el('span'),
                DRP.el('button', { type: 'submit', class: 'btn btn-primary' }, step.action || 'Save'),
            ]),
        ]);
        form.addEventListener('submit', function (event) {
            event.preventDefault();
            error.classList.add('d-none');
            const values = fields.collect();
            if (!values) { error.textContent = 'Fill in the highlighted fields to continue.'; error.classList.remove('d-none'); return; }
            try {
                const result = step.run(S, values);
                S.s.done[step.id] = true;
                S.log(step.title, result.headline);
                S.save();
                ui.results[step.id] = result;
                ui.prefill[step.id] = undefined;
                if (step.id === 'adm-brand') S.applyBrand();
                renderCounters();
                renderTabs();
                renderBody();
                const box = document.querySelector('.gd-result');
                if (box) box.scrollIntoView({ behavior: window.matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth', block: 'nearest' });
            } catch (e) {
                if (!e.guide) throw e;
                error.textContent = e.message;
                error.classList.remove('d-none');
            }
        });
        return form;
    }

    function changeRow(change) {
        if (typeof change === 'string') return DRP.el('li', { class: 'gd-change' }, [DRP.icon('check'), DRP.el('span', { text: change })]);
        const show = function (v) { return change.fmt === 'money' ? S.money(v) : change.fmt === 'qty' ? S.qty(v) + (change.unit ? ' ' + change.unit : '') : String(v); };
        const delta = change.fmt && typeof change.from === 'number' && typeof change.to === 'number' ? change.to - change.from : null;
        return DRP.el('li', { class: 'gd-change is-number' }, [
            DRP.icon('arrow-right'),
            DRP.el('span', { class: 'gd-change-label', text: change.label }),
            DRP.el('span', { class: 'gd-from', text: show(change.from) }), DRP.icon('arrow-right'),
            DRP.el('span', { class: 'gd-to', text: show(change.to) }),
            delta !== null && Math.abs(delta) > 1e-9 ? DRP.el('span', { class: 'gd-delta ' + (delta > 0 ? 'is-up' : 'is-down'), text: (delta > 0 ? '+' : '-') + show(Math.abs(delta)) }) : null,
        ]);
    }

    function resultBox(module, steps, index, result) {
        const next = steps[index + 1];
        return DRP.el('div', { class: 'gd-result', role: 'status' }, [
            DRP.el('div', { class: 'gd-result-head' }, [DRP.el('span', { class: 'gd-result-icon' }, DRP.icon('check')), DRP.el('strong', { text: result.headline })]),
            DRP.el('h4', { text: 'What just changed' }),
            DRP.el('ul', { class: 'gd-changes' }, (result.changes || []).map(changeRow)),
            (result.notes || []).filter(Boolean).length ? DRP.el('div', { class: 'gd-notes' }, result.notes.filter(Boolean).map(function (n) { return DRP.el('p', {}, [DRP.icon('info'), ' ' + n]); })) : null,
            next ? DRP.el('button', { type: 'button', class: 'btn btn-primary', onClick: function () { go(module.key, next.id); } }, ['Next: ' + next.title + ' ', DRP.icon('arrow-right')]) : null,
        ]);
    }

    // ---- Tables -------------------------------------------------------------------------------------
    function cell(value) {
        if (value && typeof value === 'object') return DRP.el('span', { class: 'drp-badge' + (value.kind ? ' drp-badge-' + value.kind : ''), text: value.text });
        return value === undefined || value === null ? '' : String(value);
    }

    function tableEl(spec) {
        const wrap = DRP.el('section', { class: 'gd-table' }, [spec.title ? DRP.el('h4', { text: spec.title }) : null]);
        if (!spec.rows.length) { wrap.append(DRP.el('p', { class: 'gd-empty', text: spec.empty || 'Nothing here yet. It appears as soon as you complete the step.' })); return wrap; }
        wrap.append(DRP.el('div', { class: 'drp-table-wrap' }, DRP.el('table', { class: 'table table-sm align-middle mb-0' }, [
            DRP.el('thead', {}, DRP.el('tr', {}, spec.columns.map(function (c) { return DRP.el('th', { class: c.align === 'end' ? 'text-end' : '', text: c.label }); }))),
            DRP.el('tbody', {}, spec.rows.slice(0, spec.limit || 12).map(function (row) {
                return DRP.el('tr', {}, spec.columns.map(function (c) { return DRP.el('td', { class: c.align === 'end' ? 'text-end gd-num' : '' }, cell(row[c.key])); }));
            })),
        ])));
        if (spec.rows.length > (spec.limit || 12)) wrap.append(DRP.el('p', { class: 'gd-muted mt-2 mb-0', text: 'Showing the latest ' + (spec.limit || 12) + ' of ' + spec.rows.length + '.' }));
        return wrap;
    }

    G.refresh = refresh;
    G.go = go;
})(window.DRPGuide);
