// Shared helpers for every signed-in page. Everything hangs off one global: DRP.
// Page data comes from the context embedded by app_base.html (permissions, urls, locale);
// it is only for showing or hiding things. The backend checks every request itself.
const DRP = (function () {
    const ctx = JSON.parse(document.getElementById('drp-context').textContent);

    // ---- DOM helpers ---------------------------------------------------
    // Text is always inserted as text, never as HTML, so user data cannot inject markup.
    function el(tag, attrs = {}, children = []) {
        const node = document.createElement(tag);
        Object.entries(attrs).forEach(function ([key, value]) {
            if (value === null || value === undefined || value === false) return;
            if (key === 'class') node.className = value;
            else if (key === 'text') node.textContent = value;
            else if (key.startsWith('on') && typeof value === 'function') node.addEventListener(key.slice(2).toLowerCase(), value);
            else node.setAttribute(key, value === true ? '' : value);
        });
        [].concat(children).forEach(function (child) {
            if (child === null || child === undefined || child === false) return;
            node.append(child.nodeType ? child : document.createTextNode(String(child)));
        });
        return node;
    }

    function icon(name, className = 'app-icon') {
        const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
        svg.setAttribute('class', className);
        svg.setAttribute('aria-hidden', 'true');
        const use = document.createElementNS('http://www.w3.org/2000/svg', 'use');
        use.setAttribute('href', '#i-' + name);
        svg.append(use);
        return svg;
    }

    // ---- Permissions ---------------------------------------------------
    function can(code) {
        return Object.prototype.hasOwnProperty.call(ctx.permissions, code);
    }

    // ---- Requests ------------------------------------------------------
    // Whether a module is switched on for the signed-in user's organization.
    function hasModule(key) {
        return ctx.modules.some(function (module) { return module.key === key; });
    }

    function url(base, params) {
        const query = toQueryString(params || {});
        return query ? base + '?' + query : base;
    }

    // Returns [ok, result] like callApi. A session that has ended sends the user to sign in.
    async function request(method, target, body) {
        const [ok, result] = await callApi(method, target, body || null, ctx.csrf);
        if (result && typeof result === 'object' && result.user_not_logged_in) {
            window.location.href = ctx.urls.login;
        }
        return [ok && result && result.success === true, result];
    }

    // Same as request() but sends a FormData body, for file uploads.
    async function upload(method, target, formData) {
        const [ok, result] = await callApi(method, target, formData, ctx.csrf, true);
        if (result && typeof result === 'object' && result.user_not_logged_in) {
            window.location.href = ctx.urls.login;
        }
        return [ok && result && result.success === true, result];
    }

    // Sends a request and saves the file the server answers with (an Excel export, a template or a report).
    async function download(method, target, body, fallbackName) {
        const headers = { 'X-CSRFToken': ctx.csrf };
        if (body) headers['Content-Type'] = 'application/json';
        let response;
        try {
            response = await fetch(target, { method: method, headers: headers, credentials: 'same-origin', body: body ? JSON.stringify(body) : undefined });
        } catch (error) {
            return [false, { error: 'The connection was lost. Please try again.' }];
        }
        if (!response.ok) {
            let result = null;
            try { result = await response.json(); } catch (error) { result = null; }
            if (result && result.user_not_logged_in) window.location.href = ctx.urls.login;
            return [false, result || { error: 'The download failed.' }];
        }
        const match = /filename="([^"]+)"/.exec(response.headers.get('Content-Disposition') || '');
        const link = document.createElement('a');
        link.href = URL.createObjectURL(await response.blob());
        link.download = (match && match[1]) || fallbackName || 'download';
        document.body.append(link);
        link.click();
        link.remove();
        setTimeout(function () { URL.revokeObjectURL(link.href); }, 1000);
        return [true, null];
    }

    // Opens the print view of a document (quotation, invoice, challan, purchase order, production card) in a new tab.
    function printDocument(type, id) {
        window.open(ctx.urls.print_document.replace('TYPE', type).replace(/0\/$/, id + '/'), '_blank', 'noopener');
    }

    // Up to 100 records for dropdowns and checklists. Returns [] when the user may not read them.
    async function fetchOptions(base, params) {
        const [ok, result] = await request('GET', url(base, Object.assign({ page_size: 100 }, params || {})));
        return ok ? result.data.results : [];
    }

    function errorText(result, fallback) {
        if (result && typeof result === 'object' && result.error) return result.error;
        return typeof result === 'string' ? result : (fallback || 'Something went wrong. Please try again.');
    }

    // ---- Formatting (uses the organization's settings) ------------------
    const localeByFormat = { international: 'en-US', european: 'de-DE', indian: 'en-IN' };
    const numberLocale = localeByFormat[ctx.locale.number_format] || 'en-US';

    function datePart(parts, type) {
        return parts.find(function (p) { return p.type === type; }).value;
    }

    function formatDate(value, withTime) {
        if (!value) return '';
        const date = new Date(value);
        if (isNaN(date)) return '';
        const options = { timeZone: ctx.locale.timezone, year: 'numeric', month: '2-digit', day: '2-digit' };
        if (withTime) Object.assign(options, { hour: '2-digit', minute: '2-digit', hourCycle: 'h23' });
        const parts = new Intl.DateTimeFormat('en-US', options).formatToParts(date);
        const dd = datePart(parts, 'day'), mm = datePart(parts, 'month'), yyyy = datePart(parts, 'year');
        const text = ctx.locale.date_format
            .replace('DD', dd).replace('MM', mm).replace('YYYY', yyyy);
        return withTime ? text + ' ' + datePart(parts, 'hour') + ':' + datePart(parts, 'minute') : text;
    }

    const fmt = {
        date: function (value) { return formatDate(value, false); },
        datetime: function (value) { return formatDate(value, true); },
        // For calendar dates ("2026-12-11") that have no time or timezone, such as a document date.
        dateOnly: function (value) {
            if (!value) return '';
            const [yyyy, mm, dd] = String(value).slice(0, 10).split('-');
            return ctx.locale.date_format.replace('DD', dd).replace('MM', mm).replace('YYYY', yyyy);
        },
        number: function (value, digits = 2) {
            if (value === null || value === undefined || value === '') return '';
            return new Intl.NumberFormat(numberLocale, { minimumFractionDigits: digits, maximumFractionDigits: digits }).format(Number(value));
        },
        // Quantities show up to 3 decimals without trailing zeros; unit costs 2 to 4.
        quantity: function (value) {
            if (value === null || value === undefined || value === '') return '';
            return new Intl.NumberFormat(numberLocale, { minimumFractionDigits: 0, maximumFractionDigits: 3 }).format(Number(value));
        },
        cost: function (value) {
            if (value === null || value === undefined || value === '') return '';
            return new Intl.NumberFormat(numberLocale, { minimumFractionDigits: 2, maximumFractionDigits: 4 }).format(Number(value));
        },
        money: function (value) {
            if (value === null || value === undefined || value === '') return '';
            return new Intl.NumberFormat(numberLocale, { style: 'currency', currency: ctx.locale.currency }).format(Number(value));
        },
    };

    // ---- Small shared pieces --------------------------------------------
    // kind: primary | success | warning | danger | (none = neutral)
    function badge(text, kind) {
        return el('span', { class: 'drp-badge' + (kind ? ' drp-badge-' + kind : ''), text: text });
    }

    function activeBadge(row) {
        return row.active ? badge('Active', 'success') : badge('Inactive');
    }

    // [{value, label}] for a select, from a list API.
    async function optionsFrom(base, params, labelOf) {
        const rows = await fetchOptions(base, params);
        return rows.map(function (row) { return { value: row.id, label: labelOf ? labelOf(row) : row.name }; });
    }

    // ---- Shell actions -------------------------------------------------
    function toggleSidebar() {
        const root = document.documentElement;
        const collapsed = root.getAttribute('data-sidebar') === 'collapsed';
        if (collapsed) root.removeAttribute('data-sidebar'); else root.setAttribute('data-sidebar', 'collapsed');
        try { localStorage.setItem('drp-sidebar', collapsed ? 'expanded' : 'collapsed'); } catch (e) { /* storage unavailable */ }
    }

    // Module menus in the sidebar open and close; which ones are open is remembered on this device.
    function openNavGroups() {
        try { return JSON.parse(localStorage.getItem('drp-nav-open') || '[]'); } catch (e) { return []; }
    }

    function toggleNavGroup(button) {
        const module = button.closest('.app-nav-module');
        const open = !module.classList.contains('is-open');
        module.classList.toggle('is-open', open);
        button.setAttribute('aria-expanded', String(open));
        const key = module.getAttribute('data-nav-group');
        const keys = openNavGroups().filter(function (k) { return k !== key; });
        if (open) keys.push(key);
        try { localStorage.setItem('drp-nav-open', JSON.stringify(keys)); } catch (e) { /* storage unavailable */ }
    }

    function restoreNavGroups() {
        const nav = document.querySelector('.app-nav');
        if (!nav) return;
        nav.classList.add('no-anim');
        const keys = openNavGroups();
        nav.querySelectorAll('.app-nav-module').forEach(function (module) {
            const open = module.classList.contains('is-open') || keys.includes(module.getAttribute('data-nav-group'));
            module.classList.toggle('is-open', open);
            module.querySelector('.app-nav-toggle').setAttribute('aria-expanded', String(open));
        });
        requestAnimationFrame(function () { requestAnimationFrame(function () { nav.classList.remove('no-anim'); }); });
    }
    restoreNavGroups();

    // The theme is saved on the user's account so it follows them to every device.
    async function toggleTheme() {
        const root = document.documentElement;
        const previous = root.getAttribute('data-theme');
        const next = previous === 'dark' ? 'light' : 'dark';
        drpApplyTheme(next);
        const [ok] = await request('POST', ctx.urls.me, { theme: next });
        if (!ok) {
            drpApplyTheme(previous);
            DRP.toast('Could not save your theme. Please try again.', 'danger');
        }
    }

    // A person's own look and feel (Modern, Elegant...). An empty choice goes back to the company's default.
    async function setTemplate(key) {
        const root = document.documentElement;
        const previous = root.getAttribute('data-template');
        const [ok] = await request('POST', ctx.urls.me, { template: key });
        if (!ok) { DRP.toast('Could not save your choice. Please try again.', 'danger'); return; }
        if (!key) { window.location.reload(); return; }
        root.setAttribute('data-template', key);
        document.querySelectorAll('[data-template-pick]').forEach(function (b) { b.classList.toggle('is-on', b.dataset.templatePick === key); b.setAttribute('aria-checked', b.dataset.templatePick === key ? 'true' : 'false'); });
        document.dispatchEvent(new CustomEvent('drp:templatechange', { detail: { template: key, previous: previous } }));
    }

    async function logout() {
        await callApi('POST', ctx.urls.logout, {}, ctx.csrf);
        window.location.href = ctx.urls.login;
    }

    return { ctx, el, icon, can, hasModule, url, request, upload, download, printDocument, setTemplate, fetchOptions, optionsFrom, errorText, fmt, badge, activeBadge, toggleSidebar, toggleNavGroup, toggleTheme, logout };
})();
