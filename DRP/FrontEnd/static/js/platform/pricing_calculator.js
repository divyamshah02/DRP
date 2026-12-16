// Price calculator: pick modules (or a bundle) and the quote adds up. Prices come from the price list
// (Platform > Price list). Nothing here is saved; it is a sales conversation tool.
const PC_ICONS = { core: 'layout', procurement: 'cart', inventory: 'box', sales: 'receipt', production: 'factory', hr: 'users', finance: 'wallet' };
const pc = { data: null, selected: new Set(['core']), hosting: 'none', notes: {} };

function PricingCalculatorInit() {
    document.getElementById('pc-reset').addEventListener('click', function () {
        pc.selected = new Set(['core']);
        pc.hosting = 'none';
        pc.notes = {};
        document.getElementById('pc-customer').value = '';
        document.getElementById('pc-users').value = '25';
        renderAll();
    });
    document.getElementById('pc-print').addEventListener('click', function () { window.print(); });
    ['pc-customer', 'pc-users'].forEach(function (id) { document.getElementById(id).addEventListener('input', renderQuote); });
    loadPrices();
}

async function loadPrices() {
    const [ok, result] = await DRP.request('GET', DRP.ctx.urls.platform_pricing);
    document.getElementById('pc-root').removeAttribute('aria-busy');
    if (!ok) {
        const box = document.getElementById('pc-error');
        box.textContent = DRP.errorText(result);
        box.classList.remove('d-none');
        return;
    }
    pc.data = result.data;
    renderAll();
}

// ---- Money -------------------------------------------------------------------
function pcMoney(value) {
    const symbol = pc.data.settings.currency_symbol || '';
    return symbol + new Intl.NumberFormat('en-IN', { maximumFractionDigits: 0 }).format(Math.round(value));
}

function pcItem(key) { return pc.data.items.find(function (item) { return item.key === key; }); }

// ---- The numbers behind the quote ---------------------------------------------
function pcSum(keys) {
    return keys.reduce(function (total, key) { const item = pcItem(key); return total + (item ? item.price : 0); }, 0);
}

function pcSameSet(a, b) {
    return a.length === b.length && a.every(function (key) { return b.includes(key); });
}

function pcQuote() {
    const keys = Array.from(pc.selected);
    const bundle = pc.data.bundles.find(function (b) { return pcSameSet(b.includes, keys); });
    const separate = pcSum(keys);
    const license = bundle ? bundle.price : separate;
    const s = pc.data.settings;
    const gst = license * s.gst_percent / 100;
    const hostingMonthly = pc.hosting === 'shared' ? s.shared_hosting_monthly : pc.hosting === 'private' ? s.private_hosting_monthly : 0;
    const amcYear = Math.max(license * s.amc_percent / 100, s.amc_minimum);
    const paidAmcMonths = Math.max(0, 36 - s.amc_included_months);
    return {
        keys, bundle, separate, license, gst, now: license + gst, hostingMonthly, hostingYear: hostingMonthly * 12,
        amcYear, amcThreeYears: amcYear * paidAmcMonths / 12,
        threeYears: license + gst + hostingMonthly * 36 + amcYear * paidAmcMonths / 12,
    };
}

// ---- Changing the selection -----------------------------------------------------
function pcToggle(key) {
    const item = pcItem(key);
    if (!item || item.is_core) return;
    pc.notes = {};
    if (pc.selected.has(key)) {
        pc.selected.delete(key);
        pc.data.items.forEach(function (other) {
            if (pc.selected.has(other.key) && other.requires.includes(key)) {
                pc.selected.delete(other.key);
                pc.notes[other.key] = other.name + ' was removed because it needs ' + item.name + '.';
            }
        });
    } else {
        pc.selected.add(key);
        item.requires.forEach(function (need) {
            if (!pc.selected.has(need)) {
                pc.selected.add(need);
                pc.notes[need] = pcItem(need).name + ' was added because ' + item.name + ' needs it.';
            }
        });
    }
    renderAll();
}

function pcApplyBundle(bundle) {
    pc.selected = new Set(bundle.includes);
    pc.notes = {};
    renderAll();
}

// ---- Drawing ----------------------------------------------------------------------
function renderAll() {
    renderModules();
    renderBundles();
    renderHosting();
    renderQuote();
}

function renderModules() {
    document.getElementById('pc-modules').replaceChildren(...pc.data.items.map(function (item) {
        const on = pc.selected.has(item.key);
        const card = DRP.el('button', {
            type: 'button', class: 'pc-module' + (on ? ' is-on' : '') + (item.is_core ? ' is-core' : ''), 'aria-pressed': on ? 'true' : 'false',
            disabled: item.is_core, onClick: function () { pcToggle(item.key); },
        }, [
            DRP.el('span', { class: 'pc-module-icon' }, DRP.icon(PC_ICONS[item.key] || 'box')),
            DRP.el('span', { class: 'pc-module-body' }, [
                DRP.el('span', { class: 'pc-module-name', text: item.name }),
                DRP.el('span', { class: 'pc-module-desc', text: item.description }),
                pc.notes[item.key] ? DRP.el('span', { class: 'pc-module-note', text: pc.notes[item.key] }) : null,
                item.requires.length ? DRP.el('span', { class: 'pc-module-need', text: 'Needs ' + item.requires.map(function (k) { return pcItem(k).name.replace(' Management', ''); }).join(', ') }) : null,
            ]),
            DRP.el('span', { class: 'pc-module-price' }, [
                DRP.el('strong', { text: pcMoney(item.price) }),
                DRP.el('span', { class: 'pc-switch', 'aria-hidden': 'true' }, item.is_core ? 'Included' : (on ? 'Added' : 'Add')),
            ]),
        ]);
        return card;
    }));
}

function renderBundles() {
    const quote = pcQuote();
    const better = pc.data.bundles.filter(function (b) {
        return !quote.bundle && b.includes.length > 1 && quote.keys.every(function (k) { return b.includes.includes(k); }) && b.price < quote.separate && quote.keys.length > 1;
    }).sort(function (a, b) { return a.price - b.price; })[0];
    const hint = document.getElementById('pc-suggest');
    if (better) {
        hint.classList.remove('d-none');
        hint.replaceChildren(
            DRP.icon('info'),
            DRP.el('span', { text: better.name + ' includes everything you picked' + (better.includes.length > quote.keys.length ? ' and more' : '') + ', and costs ' + pcMoney(quote.separate - better.price) + ' less.' }),
            DRP.el('button', { type: 'button', class: 'btn btn-sm btn-primary', onClick: function () { pcApplyBundle(better); } }, 'Use this bundle'));
    } else {
        hint.classList.add('d-none');
    }
    document.getElementById('pc-bundles').replaceChildren(...pc.data.bundles.map(function (bundle) {
        const active = quote.bundle && quote.bundle.id === bundle.id;
        const saving = bundle.separate_price - bundle.price;
        return DRP.el('button', { type: 'button', class: 'pc-bundle' + (active ? ' is-on' : '') + (bundle.highlight ? ' is-highlight' : ''), 'aria-pressed': active ? 'true' : 'false', onClick: function () { pcApplyBundle(bundle); } }, [
            bundle.tag ? DRP.el('span', { class: 'pc-bundle-tag', text: bundle.tag }) : null,
            DRP.el('span', { class: 'pc-bundle-name', text: bundle.name }),
            DRP.el('strong', { class: 'pc-bundle-price', text: pcMoney(bundle.price) }),
            DRP.el('span', { class: 'pc-bundle-parts', text: bundle.includes.map(function (k) { return pcItem(k) ? pcItem(k).name.replace(' Management', '').replace('Core ERP Platform', 'Core').replace(' & Workforce', '').replace(' & Accounts', '') : k; }).join(' + ') }),
            saving > 0 ? DRP.el('span', { class: 'pc-bundle-save', text: 'Save ' + pcMoney(saving) }) : null,
        ]);
    }));
}

function renderHosting() {
    const s = pc.data.settings;
    const options = [
        { key: 'none', title: 'No hosting', text: 'The customer hosts it themselves or decides later.' },
        { key: 'shared', title: 'Shared hosting', text: pcMoney(s.shared_hosting_monthly) + ' a month. A cost-effective cloud option.' },
        { key: 'private', title: 'Private hosting', text: pcMoney(s.private_hosting_monthly) + ' a month. A more isolated cloud environment.' },
    ];
    document.getElementById('pc-hosting').replaceChildren(...options.map(function (option) {
        return DRP.el('button', { type: 'button', role: 'radio', 'aria-checked': pc.hosting === option.key ? 'true' : 'false',
            class: 'pc-choice' + (pc.hosting === option.key ? ' is-on' : ''), onClick: function () { pc.hosting = option.key; renderHosting(); renderQuote(); } }, [
            DRP.el('strong', { text: option.title }), DRP.el('span', { text: option.text })]);
    }));
}

let pcShown = {};
function pcCount(el, value) {
    // Numbers glide to their new value so a change is easy to follow on a shared screen.
    const key = el.id || el;
    const from = pcShown[key] === undefined ? value : pcShown[key];
    pcShown[key] = value;
    if (from === value || window.matchMedia('(prefers-reduced-motion: reduce)').matches) { el.textContent = pcMoney(value); return; }
    const start = performance.now();
    const step = function (now) {
        const t = Math.min(1, (now - start) / 420);
        el.textContent = pcMoney(from + (value - from) * (1 - Math.pow(1 - t, 3)));
        if (t < 1) requestAnimationFrame(step);
    };
    requestAnimationFrame(step);
}

function renderQuote() {
    if (!pc.data) return;
    const s = pc.data.settings;
    const q = pcQuote();
    const customer = document.getElementById('pc-customer').value.trim();
    const users = Number(document.getElementById('pc-users').value) || 0;
    document.getElementById('pc-quote-title').textContent = customer ? 'Quote for ' + customer : 'Your quote';
    document.getElementById('pc-quote-date').textContent = new Date().toLocaleDateString('en-IN', { day: 'numeric', month: 'long', year: 'numeric' });

    const lines = [];
    if (q.bundle) {
        lines.push(['Bundle: ' + q.bundle.name, pcMoney(q.bundle.price), 'is-strong']);
        q.keys.forEach(function (key) { lines.push(['  ' + pcItem(key).name, '', 'is-sub']); });
        if (q.separate > q.bundle.price) lines.push(['Bought separately ' + pcMoney(q.separate), 'You save ' + pcMoney(q.separate - q.bundle.price), 'is-save']);
    } else {
        q.keys.forEach(function (key) { lines.push([pcItem(key).name, pcMoney(pcItem(key).price), '']); });
    }
    lines.push(['Subtotal', pcMoney(q.license), 'is-rule']);
    lines.push(['GST at ' + s.gst_percent + '%', pcMoney(q.gst), '']);
    document.getElementById('pc-lines').replaceChildren(...lines.map(function (line) {
        return DRP.el('div', { class: 'pc-line ' + line[2] }, [DRP.el('span', { text: line[0].trim() }), DRP.el('span', { text: line[1] })]);
    }));
    pcCount(document.getElementById('pc-total-now'), q.now);
    document.getElementById('pc-total-note').textContent = 'One-time license, GST included. Unlimited users' + (users ? ', so ' + users + ' people cost nothing extra' : '') + '.';

    const facts = [];
    if (q.hostingMonthly) facts.push(['Hosting', pcMoney(q.hostingMonthly) + ' / month', pcMoney(q.hostingYear) + ' for the first year, GST extra']);
    facts.push(['Maintenance (AMC)', pcMoney(q.amcYear) + ' / year',
        s.amc_included_months ? 'First ' + s.amc_included_months + ' months included. Then ' + s.amc_percent + '% of the license, never below ' + pcMoney(s.amc_minimum) + '.' : s.amc_percent + '% of the license, never below ' + pcMoney(s.amc_minimum) + '.']);
    facts.push(['First year in total', pcMoney(q.now + q.hostingYear), 'License with GST' + (q.hostingYear ? ' plus hosting' : '')]);
    facts.push(['Three years in total', pcMoney(q.threeYears), 'Includes hosting and maintenance after the included period']);
    document.getElementById('pc-facts').replaceChildren(...facts.map(function (fact) {
        return DRP.el('div', { class: 'pc-fact' }, [DRP.el('dt', { text: fact[0] }), DRP.el('dd', {}, [DRP.el('strong', { text: fact[1] }), DRP.el('small', { text: fact[2] })])]);
    }));
    document.getElementById('pc-foot').textContent = 'Prices in ' + (s.currency_symbol || 'INR') + '. Hosting and maintenance are billed separately and taxes are additional. A ' + s.trial_days + '-day trial is available. Final scope and terms are confirmed in the formal proposal.';
}
