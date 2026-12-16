// DRP.toast(message, type) - short notice in the bottom corner. type: success | danger | info
DRP.toast = function (message, type = 'success') {
    const icons = { success: 'check-circle', danger: 'alert-circle', info: 'info' };
    const body = DRP.el('div', { class: 'drp-toast-body drp-toast-' + type }, [
        DRP.icon(icons[type] || 'info'),
        DRP.el('div', { class: 'flex-grow-1', text: message }),
        DRP.el('button', { type: 'button', class: 'btn-close', 'data-bs-dismiss': 'toast', 'aria-label': 'Close' }),
    ]);
    const toast = DRP.el('div', {
        class: 'toast', role: type === 'danger' ? 'alert' : 'status',
        'aria-live': type === 'danger' ? 'assertive' : 'polite', 'aria-atomic': 'true',
    }, body);

    document.getElementById('drp-toasts').append(toast);
    toast.addEventListener('hidden.bs.toast', function () { toast.remove(); });
    bootstrap.Toast.getOrCreateInstance(toast, { delay: type === 'danger' ? 7000 : 4000 }).show();
};
