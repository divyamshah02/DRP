// Price list editor for platform administrators: module prices, bundles and the GST, maintenance
// and hosting terms that feed the price calculator.
const pe = { saved: null, draft: null };

const PE_SETTINGS = [
    { name: 'gst_percent', label: 'GST (%)', help: 'Added to the license price.', step: '0.01' },
    { name: 'amc_percent', label: 'Maintenance (% a year)', help: 'Of the license value.', step: '0.01' },
    { name: 'amc_minimum', label: 'Least maintenance a year', help: 'Charged when the percentage comes to less.', step: '1' },
    { name: 'amc_included_months', label: 'Maintenance included (months)', help: 'Free with the license.', step: '1' },
    { name: 'shared_hosting_monthly', label: 'Shared hosting a month', help: '', step: '1' },
    { name: 'private_hosting_monthly', label: 'Private hosting a month', help: '', step: '1' },
    { name: 'trial_days', label: 'Trial (days)', help: 'Shown on the quote.', step: '1' },
    { name: 'currency_symbol', label: 'Currency symbol', help: 'Shown before every amount.', type: 'text' },
];

function PricingEditorInit() {
    document.getElementById('pe-save').addEventListener('click', save);
    document.getElementById('pe-discard').addEventListener('click', function () {
        pe.draft = JSON.parse(JSON.stringify(pe.saved));
        draw();
        markClean();
    });
    window.addEventListener('beforeunload', function (event) {
        if (!document.getElementById('pe-savebar').hidden) { event.preventDefault(); event.returnValue = ''; }
    });
    load();
}

async function load() {
    const [ok, result] = await DRP.request('GET', DRP.ctx.urls.platform_pricing);
    document.getElementById('pe-root').removeAttribute('aria-busy');
    if (!ok) {
        const box = document.getElementById('pe-error');
        box.textContent = DRP.errorText(result);
        box.classList.remove('d-none');
        return;
    }
    pe.saved = result.data;
    pe.draft = JSON.parse(JSON.stringify(result.data));
    draw();
}

function markDirty() {
    document.getElementById('pe-savebar').hidden = false;
}

function markClean() {
    document.getElementById('pe-savebar').hidden = true;
}

function numberInput(value, onInput, step, label) {
    const input = DRP.el('input', { class: 'form-control', type: 'number', min: '0', step: step || '1', value: String(value), inputmode: 'decimal', 'aria-label': label });
    input.addEventListener('input', function () { onInput(input.value === '' ? 0 : Number(input.value)); markDirty(); });
    return input;
}

function textInput(value, onInput, label, max) {
    const input = DRP.el('input', { class: 'form-control', type: 'text', value: value, maxlength: String(max || 100), 'aria-label': label });
    input.addEventListener('input', function () { onInput(input.value); markDirty(); });
    return input;
}

function draw() {
    document.getElementById('pe-root').replaceChildren(drawItems(), drawBundles(), drawTerms());
}

// ---- Module prices -------------------------------------------------------------
function drawItems() {
    const rows = pe.draft.items.map(function (item) {
        return DRP.el('tr', {}, [
            DRP.el('td', {}, [DRP.el('strong', { text: item.name }), item.is_core ? DRP.el('span', { class: 'drp-badge drp-badge-primary ms-2', text: 'Always included' }) : null,
                item.requires.length ? DRP.el('div', { class: 'text-muted small', text: 'Needs ' + item.requires.join(', ') }) : null]),
            DRP.el('td', {}, textInput(item.description, function (v) { item.description = v; }, 'Description of ' + item.name, 300)),
            DRP.el('td', { class: 'pe-price-cell' }, numberInput(item.price, function (v) { item.price = v; refreshBundleMath(); }, '1', 'Price of ' + item.name)),
        ]);
    });
    return DRP.el('section', { class: 'card', 'aria-labelledby': 'pe-items-title' }, [
        DRP.el('div', { class: 'card-body' }, [
            DRP.el('h2', { class: 'h6 mb-1', id: 'pe-items-title', text: 'Module prices' }),
            DRP.el('p', { class: 'text-muted small mb-3', text: 'The one-time license price of each module, before GST.' }),
            DRP.el('div', { class: 'drp-table-wrap' }, DRP.el('table', { class: 'table align-middle mb-0 pe-table' }, [
                DRP.el('thead', {}, DRP.el('tr', {}, [DRP.el('th', { text: 'Module' }), DRP.el('th', { text: 'What it covers' }), DRP.el('th', { class: 'pe-price-cell', text: 'Price' })])),
                DRP.el('tbody', {}, rows)])),
        ]),
    ]);
}

// ---- Bundles ----------------------------------------------------------------------
function bundleSeparate(bundle) {
    return bundle.includes.reduce(function (total, key) { const item = pe.draft.items.find(function (i) { return i.key === key; }); return total + (item ? item.price : 0); }, 0);
}

function bundleMath(bundle) {
    const separate = bundleSeparate(bundle);
    const saving = separate - bundle.price;
    const symbol = pe.draft.settings.currency_symbol || '';
    const fmt = function (n) { return symbol + new Intl.NumberFormat('en-IN', { maximumFractionDigits: 0 }).format(Math.round(n)); };
    return { text: 'Bought one by one: ' + fmt(separate) + (saving > 0 ? '. This bundle saves ' + fmt(saving) + '.' : saving < 0 ? '. The bundle costs more than buying separately.' : '.'), warn: saving <= 0 };
}

function refreshBundleMath() {
    document.querySelectorAll('[data-bundle-math]').forEach(function (el) {
        const bundle = pe.draft.bundles[Number(el.dataset.bundleMath)];
        const math = bundleMath(bundle);
        el.textContent = math.text;
        el.classList.toggle('is-warn', math.warn);
    });
}

function drawBundles() {
    const holder = DRP.el('div', { class: 'pe-bundles' });
    pe.draft.bundles.forEach(function (bundle, index) {
        const math = DRP.el('p', { class: 'pe-math', 'data-bundle-math': String(index) });
        const boxes = pe.draft.items.map(function (item) {
            const box = DRP.el('input', { type: 'checkbox', class: 'form-check-input', id: 'pe-b' + index + '-' + item.key, disabled: item.is_core });
            box.checked = bundle.includes.includes(item.key);
            box.addEventListener('change', function () {
                const set = new Set(bundle.includes);
                if (box.checked) { set.add(item.key); item.requires.forEach(function (k) { set.add(k); }); } else set.delete(item.key);
                bundle.includes = pe.draft.items.map(function (i) { return i.key; }).filter(function (k) { return set.has(k) || k === 'core'; });
                markDirty();
                draw();
            });
            return DRP.el('div', { class: 'form-check' }, [box, DRP.el('label', { class: 'form-check-label', for: box.id, text: item.name.replace(' Management', '') })]);
        });
        const highlight = DRP.el('input', { type: 'checkbox', class: 'form-check-input', id: 'pe-h' + index });
        highlight.checked = Boolean(bundle.highlight);
        highlight.addEventListener('change', function () { bundle.highlight = highlight.checked; markDirty(); });
        holder.append(DRP.el('div', { class: 'pe-bundle' }, [
            DRP.el('div', { class: 'row g-3' }, [
                DRP.el('div', { class: 'col-md-5' }, [DRP.el('label', { class: 'form-label', text: 'Bundle name' }), textInput(bundle.name, function (v) { bundle.name = v; }, 'Bundle name', 100)]),
                DRP.el('div', { class: 'col-md-3' }, [DRP.el('label', { class: 'form-label', text: 'Badge' }), textInput(bundle.tag, function (v) { bundle.tag = v; }, 'Badge', 30)]),
                DRP.el('div', { class: 'col-md-4' }, [DRP.el('label', { class: 'form-label', text: 'Bundle price' }), numberInput(bundle.price, function (v) { bundle.price = v; refreshBundleMath(); }, '1', 'Bundle price')]),
            ]),
            DRP.el('div', { class: 'pe-includes' }, boxes),
            DRP.el('div', { class: 'd-flex flex-wrap justify-content-between align-items-center gap-2 mt-2' }, [
                math,
                DRP.el('div', { class: 'd-flex align-items-center gap-3' }, [
                    DRP.el('div', { class: 'form-check mb-0' }, [highlight, DRP.el('label', { class: 'form-check-label', for: highlight.id, text: 'Highlight as the popular one' })]),
                    DRP.el('button', { type: 'button', class: 'btn btn-sm btn-outline-danger', onClick: function () { pe.draft.bundles.splice(index, 1); markDirty(); draw(); } }, [DRP.icon('x'), ' Remove']),
                ]),
            ]),
        ]));
    });
    const section = DRP.el('section', { class: 'card', 'aria-labelledby': 'pe-bundles-title' }, DRP.el('div', { class: 'card-body' }, [
        DRP.el('div', { class: 'd-flex flex-wrap justify-content-between align-items-center gap-2 mb-3' }, [
            DRP.el('div', {}, [DRP.el('h2', { class: 'h6 mb-1', id: 'pe-bundles-title', text: 'Bundles' }), DRP.el('p', { class: 'text-muted small mb-0', text: 'Ready-made groups sold at one price. Core is always inside.' })]),
            DRP.el('button', { type: 'button', class: 'btn btn-outline-primary', onClick: function () {
                pe.draft.bundles.push({ id: null, name: 'New bundle', tag: '', price: 0, includes: ['core'], highlight: false });
                markDirty();
                draw();
            } }, [DRP.icon('plus'), ' Add a bundle']),
        ]),
        pe.draft.bundles.length ? holder : DRP.el('p', { class: 'text-muted mb-0', text: 'No bundles yet.' }),
    ]));
    requestAnimationFrame(refreshBundleMath);
    return section;
}

// ---- Terms ----------------------------------------------------------------------------
function drawTerms() {
    const fields = PE_SETTINGS.map(function (field) {
        const input = field.type === 'text'
            ? textInput(pe.draft.settings[field.name], function (v) { pe.draft.settings[field.name] = v; }, field.label, 5)
            : numberInput(pe.draft.settings[field.name], function (v) { pe.draft.settings[field.name] = v; refreshBundleMath(); }, field.step, field.label);
        return DRP.el('div', { class: 'col-md-3 col-sm-6' }, [DRP.el('label', { class: 'form-label', text: field.label }), input, field.help ? DRP.el('div', { class: 'form-text', text: field.help }) : null]);
    });
    return DRP.el('section', { class: 'card', 'aria-labelledby': 'pe-terms-title' }, DRP.el('div', { class: 'card-body' }, [
        DRP.el('h2', { class: 'h6 mb-1', id: 'pe-terms-title', text: 'Tax, maintenance and hosting' }),
        DRP.el('p', { class: 'text-muted small mb-3', text: 'Terms that go with every quote.' }),
        DRP.el('div', { class: 'row g-3' }, fields),
    ]));
}

// ---- Saving -------------------------------------------------------------------------------
async function save() {
    const button = document.getElementById('pe-save');
    if (button.disabled) return;
    const box = document.getElementById('pe-error');
    box.classList.add('d-none');
    button.disabled = true;
    button.querySelector('.spinner-border').classList.remove('d-none');
    const body = {
        settings: pe.draft.settings,
        items: pe.draft.items.map(function (i) { return { key: i.key, price: i.price, description: i.description }; }),
        bundles: pe.draft.bundles.map(function (b) { return { id: b.id, name: b.name, tag: b.tag, price: b.price, includes: b.includes, highlight: Boolean(b.highlight) }; }),
    };
    const [ok, result] = await DRP.request('POST', DRP.ctx.urls.platform_pricing, body);
    button.disabled = false;
    button.querySelector('.spinner-border').classList.add('d-none');
    if (!ok) {
        box.textContent = DRP.errorText(result);
        box.classList.remove('d-none');
        window.scrollTo({ top: 0, behavior: 'smooth' });
        return;
    }
    pe.saved = result.data;
    pe.draft = JSON.parse(JSON.stringify(result.data));
    draw();
    markClean();
    DRP.toast('Price list saved. The calculator uses it from now on.');
}
