// DRP.openForm - a modal form built from a field list (see components/fields.js for field types).
//
//   DRP.openForm({
//       title: 'Add branch', submitText: 'Save', size: 'lg',
//       fields: [{ name: 'name', label: 'Name', type: 'text', required: true, col: 6 }],
//       values: { name: 'Existing value' },                       // optional initial values
//       onSubmit: (values) => DRP.request('POST', url, values),   // must return [ok, result]
//       onSuccess: (result) => table.reload(),
//   });
DRP.openForm = function (config) {
    const uid = 'f' + Math.random().toString(36).slice(2, 8);
    const fields = new DRP.Fields(config.fields, config.values || {});
    const alertBox = DRP.el('div', { class: 'alert alert-danger d-none', role: 'alert' });

    const submitBtn = DRP.el('button', { type: 'submit', class: 'btn btn-primary' }, [
        DRP.el('span', { class: 'spinner-border spinner-border-sm me-2 d-none', 'aria-hidden': 'true' }),
        DRP.el('span', { class: 'btn-text', text: config.submitText || 'Save' }),
    ]);
    submitBtn.classList.toggle('d-none', Boolean(config.hideSubmit));
    const titleId = uid + '-title';
    const form = DRP.el('form', { novalidate: true }, [
        DRP.el('div', { class: 'modal-body' }, [alertBox, fields.node]),
        DRP.el('div', { class: 'modal-footer' }, [
            DRP.el('button', { type: 'button', class: 'btn btn-outline-secondary', 'data-bs-dismiss': 'modal', text: 'Cancel' }),
            submitBtn,
        ]),
    ]);
    const modalEl = DRP.el('div', { class: 'modal fade', tabindex: '-1', 'aria-labelledby': titleId, 'aria-hidden': 'true' },
        DRP.el('div', { class: 'modal-dialog modal-dialog-centered modal-dialog-scrollable modal-' + (config.size || 'lg') },
            DRP.el('div', { class: 'modal-content' }, [
                DRP.el('div', { class: 'modal-header' }, [
                    DRP.el('h2', { class: 'modal-title h5', id: titleId, text: config.title }),
                    DRP.el('button', { type: 'button', class: 'btn-close', 'data-bs-dismiss': 'modal', 'aria-label': 'Close' }),
                ]),
                form,
            ])));

    function setBusy(busy) {
        submitBtn.disabled = busy;
        submitBtn.querySelector('.spinner-border').classList.toggle('d-none', !busy);
    }

    form.addEventListener('submit', async function (event) {
        event.preventDefault();
        if (submitBtn.disabled) return;
        alertBox.classList.add('d-none');

        const values = fields.collect();
        if (!values) {
            alertBox.textContent = 'Please fill in the required fields.';
            alertBox.classList.remove('d-none');
            return;
        }

        setBusy(true);
        const [ok, result] = await config.onSubmit(values);
        setBusy(false);

        if (!ok) {
            alertBox.textContent = DRP.errorText(result);
            alertBox.classList.remove('d-none');
            return;
        }
        // Bootstrap ignores hide() while the opening animation is still running.
        if (!isShown) await new Promise(function (resolve) { modalEl.addEventListener('shown.bs.modal', resolve, { once: true }); });
        modal.hide();
        if (config.onSuccess) config.onSuccess(result);
    });

    document.body.append(modalEl);
    const modal = new bootstrap.Modal(modalEl);
    let isShown = false;
    modalEl.addEventListener('shown.bs.modal', function () {
        isShown = true;
        const first = modalEl.querySelector('input:not([disabled]):not([type=checkbox]), select:not([disabled]), textarea');
        if (first) first.focus();
    });
    modalEl.addEventListener('hidden.bs.modal', function () { modal.dispose(); modalEl.remove(); });
    modal.show();
};
