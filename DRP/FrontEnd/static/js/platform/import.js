// Bulk import: pick what to import, download the template, upload it, check every row, then import the good ones.
let importState = { types: [], job: null, onlyProblems: false, page: 1, busy: false };
const IMPORT_PAGE_SIZE = 50;

async function ImportInit() {
    const [ok, result] = await DRP.request('GET', DRP.ctx.urls.core_imports);
    if (!ok) {
        document.getElementById('import-root').replaceChildren(DRP.el('div', { class: 'alert alert-danger', text: DRP.errorText(result) }));
        return;
    }
    importState.types = result.data.types;
    const select = document.getElementById('import-type');
    if (!importState.types.length) {
        document.getElementById('import-root').replaceChildren(DRP.el('div', { class: 'alert alert-warning', text: 'Your role cannot import anything yet. Ask an administrator for access.' }));
        return;
    }
    importState.types.forEach(function (t) { select.append(DRP.el('option', { value: t.key, text: t.label })); });
    const wanted = new URLSearchParams(window.location.search).get('type');
    if (wanted && importState.types.some(function (t) { return t.key === wanted; })) select.value = wanted;
    select.addEventListener('change', function () { resetJob(); showType(); });
    document.getElementById('btn-template').addEventListener('click', downloadTemplate);
    document.getElementById('btn-check').addEventListener('click', checkFile);
    document.getElementById('btn-import').addEventListener('click', runImport);
    document.getElementById('import-file').addEventListener('change', resetJob);
    showType();
}

function currentType() {
    const key = document.getElementById('import-type').value;
    return importState.types.find(function (t) { return t.key === key; });
}

function showType() {
    const type = currentType();
    document.getElementById('import-description').textContent = type.description;
    const table = document.getElementById('import-columns');
    table.replaceChildren(
        DRP.el('thead', {}, DRP.el('tr', {}, ['Column', 'Needed', 'What to enter', 'Example'].map(function (h) { return DRP.el('th', { scope: 'col', text: h }); }))),
        DRP.el('tbody', {}, type.columns.map(function (c) {
            return DRP.el('tr', {}, [
                DRP.el('td', { class: 'fw-semibold', text: c.header }),
                DRP.el('td', {}, c.required ? DRP.badge('Required', 'warning') : DRP.el('span', { class: 'text-muted', text: 'Optional' })),
                DRP.el('td', { class: 'text-muted', text: c.help || '' }),
                DRP.el('td', { class: 'font-monospace small', text: c.example || '' }),
            ]);
        })));
}

function resetJob() {
    importState.job = null;
    importState.page = 1;
    importState.onlyProblems = false;
    document.getElementById('import-banner').replaceChildren();
    document.getElementById('import-results').replaceChildren();
    document.getElementById('btn-import').disabled = true;
}

async function downloadTemplate() {
    const type = currentType();
    const [ok, result] = await DRP.download('GET', DRP.url(DRP.ctx.urls.core_imports + 'template/', { type: type.key }), null, type.key + '-template.xlsx');
    if (!ok) DRP.toast(DRP.errorText(result), 'danger');
}

function setBusy(busy, label) {
    importState.busy = busy;
    const check = document.getElementById('btn-check');
    check.disabled = busy;
    check.textContent = busy && label === 'check' ? 'Checking...' : 'Check file';
    const run = document.getElementById('btn-import');
    run.textContent = busy && label === 'import' ? 'Importing...' : 'Import';
    run.disabled = busy || !importState.job || importState.job.status !== 'checked' || importState.job.ready_rows === 0;
}

async function checkFile() {
    const file = document.getElementById('import-file').files[0];
    if (!file) { DRP.toast('Choose the Excel file you filled in first.', 'warning'); return; }
    const data = new FormData();
    data.append('type', currentType().key);
    data.append('file', file);
    setBusy(true, 'check');
    const [ok, result] = await DRP.upload('POST', DRP.ctx.urls.core_imports + 'check/', data);
    if (!ok) {
        importState.job = null;
        setBusy(false);
        document.getElementById('import-results').replaceChildren();
        showBanner('danger', DRP.errorText(result, 'The file could not be checked.'));
        return;
    }
    importState.job = result.data;
    importState.page = 1;
    importState.onlyProblems = result.data.ready_rows < result.data.total_rows;
    setBusy(false);
    render();
}

async function runImport() {
    const job = importState.job;
    setBusy(true, 'import');
    const [ok, result] = await DRP.request('POST', DRP.ctx.urls.core_imports + job.id + '/import/', {});
    if (!ok) { setBusy(false); showBanner('danger', DRP.errorText(result, 'The import could not finish.')); return; }
    importState.job = result.data;
    importState.page = 1;
    importState.onlyProblems = result.data.skipped_rows > 0;
    setBusy(false);
    render();
    DRP.toast('Imported ' + result.data.imported_rows + ' of ' + result.data.total_rows + ' rows.');
}

function showBanner(tone, text, extra) {
    const box = DRP.el('div', { class: 'alert alert-' + tone + ' mb-0 d-flex flex-wrap justify-content-between align-items-center gap-2' }, [DRP.el('span', {}, text)]);
    if (extra) box.append(extra);
    document.getElementById('import-banner').replaceChildren(box);
}

function render() {
    const job = importState.job;
    const bad = job.skipped_rows;
    const imported = job.status === 'imported';
    const report = DRP.el('button', { type: 'button', class: 'btn btn-sm btn-outline-secondary', onClick: function () {
        DRP.download('GET', DRP.ctx.urls.core_imports + job.id + '/report/', null, 'import-report.xlsx');
    } }, [DRP.icon('download'), ' Download report']);
    if (imported) {
        showBanner(bad ? 'warning' : 'success',
            job.imported_rows + ' of ' + job.total_rows + ' rows were imported.' + (bad ? ' ' + bad + ' could not be imported. Fix them in your file using the How to fix column, then upload it again.' : ''), bad ? report : null);
    } else if (job.ready_rows === 0) {
        showBanner('warning', '0 of ' + job.total_rows + ' rows are ready to import. ' + bad + ' rows need fixing and will be skipped. Fix them in your file using the How to fix column, then upload it again.', report);
    } else if (bad) {
        showBanner('warning', job.ready_rows + ' of ' + job.total_rows + ' rows are ready to import. ' + bad + ' rows need fixing and will be skipped. Fix them in your file using the How to fix column, then upload it again.', report);
    } else {
        showBanner('success', 'All ' + job.total_rows + ' rows are ready to import.');
    }
    document.getElementById('btn-import').disabled = imported || job.ready_rows === 0;
    renderResults();
}

const RESULT_BADGE = { ready: ['Ready', 'success'], skipped: ['Skipped', 'danger'], imported: ['Imported', 'success'], failed: ['Failed', 'danger'] };

function renderResults() {
    const job = importState.job;
    const rows = job.rows.filter(function (r) { return !importState.onlyProblems || r.status === 'skipped' || r.status === 'failed'; });
    const pages = Math.max(1, Math.ceil(rows.length / IMPORT_PAGE_SIZE));
    importState.page = Math.min(importState.page, pages);
    const slice = rows.slice((importState.page - 1) * IMPORT_PAGE_SIZE, importState.page * IMPORT_PAGE_SIZE);

    const toggle = DRP.el('div', { class: 'form-check form-switch mb-0' }, [
        DRP.el('input', { class: 'form-check-input', type: 'checkbox', id: 'only-problems', checked: importState.onlyProblems }),
        DRP.el('label', { class: 'form-check-label small', for: 'only-problems', text: 'Show only rows that need fixing' }),
    ]);
    toggle.querySelector('input').addEventListener('change', function (event) {
        importState.onlyProblems = event.target.checked;
        importState.page = 1;
        renderResults();
    });
    const pager = pages > 1 ? DRP.el('div', { class: 'd-flex align-items-center gap-2' }, [
        DRP.el('button', { type: 'button', class: 'btn btn-sm btn-outline-secondary', disabled: importState.page <= 1, 'aria-label': 'Previous page', onClick: function () { importState.page -= 1; renderResults(); } }, DRP.icon('chevron-left')),
        DRP.el('span', { class: 'small text-muted', text: 'Page ' + importState.page + ' of ' + pages }),
        DRP.el('button', { type: 'button', class: 'btn btn-sm btn-outline-secondary', disabled: importState.page >= pages, 'aria-label': 'Next page', onClick: function () { importState.page += 1; renderResults(); } }, DRP.icon('chevron-right')),
    ]) : null;

    const table = DRP.el('table', { class: 'table align-middle mb-0' }, [
        DRP.el('thead', {}, DRP.el('tr', {}, ['Row', 'Name', 'Result', 'Problem', 'How to fix'].map(function (h) { return DRP.el('th', { scope: 'col', text: h }); }))),
        DRP.el('tbody', {}, slice.length ? slice.map(function (r) {
            const badge = RESULT_BADGE[r.status] || [r.status, null];
            return DRP.el('tr', {}, [
                DRP.el('td', { class: 'text-muted', text: String(r.row) }),
                DRP.el('td', { class: 'fw-semibold', text: r.name || '—' }),
                DRP.el('td', {}, DRP.badge(badge[0], badge[1])),
                DRP.el('td', { text: r.problem || '' }),
                DRP.el('td', { class: 'text-muted', text: r.fix || '' }),
            ]);
        }) : DRP.el('tr', {}, DRP.el('td', { colspan: '5', class: 'text-center text-muted py-4', text: 'Nothing to show.' }))),
    ]);
    document.getElementById('import-results').replaceChildren(
        DRP.el('div', { class: 'd-flex flex-wrap justify-content-between align-items-center gap-2 px-3 py-2 border-top' }, [toggle, pager]),
        DRP.el('div', { class: 'drp-table-wrap' }, table));
}
