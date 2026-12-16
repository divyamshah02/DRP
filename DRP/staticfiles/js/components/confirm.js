// DRP.confirm({title, message, confirmText, danger}) -> Promise<boolean>
// One shared dialog; resolves true only when the user presses the confirm button.
DRP.confirm = function ({ title, message, confirmText = 'Confirm', danger = false }) {
    return new Promise(function (resolve) {
        const modalEl = document.getElementById('drp-confirm');
        const okBtn = document.getElementById('drp-confirm-ok');
        document.getElementById('drp-confirm-title').textContent = title;
        document.getElementById('drp-confirm-message').textContent = message;
        okBtn.textContent = confirmText;
        okBtn.className = 'btn ' + (danger ? 'btn-danger' : 'btn-primary');

        const modal = bootstrap.Modal.getOrCreateInstance(modalEl);
        let confirmed = false;
        let isShown = false;

        function onShown() { isShown = true; }
        function onOk() {
            confirmed = true;
            // Bootstrap ignores hide() while the opening animation is still running.
            if (isShown) modal.hide();
            else modalEl.addEventListener('shown.bs.modal', function () { modal.hide(); }, { once: true });
        }
        function onHidden() {
            okBtn.removeEventListener('click', onOk);
            modalEl.removeEventListener('shown.bs.modal', onShown);
            resolve(confirmed);
        }

        okBtn.addEventListener('click', onOk);
        modalEl.addEventListener('shown.bs.modal', onShown);
        modalEl.addEventListener('hidden.bs.modal', onHidden, { once: true });
        modal.show();
    });
};
