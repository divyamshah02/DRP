function DesignSystemInit() {
    const root = document.documentElement;

    const templateButtons = document.querySelectorAll('[data-template-choice]');
    function markActiveTemplate() {
        const current = root.getAttribute('data-template');
        templateButtons.forEach(function (btn) {
            const active = btn.dataset.templateChoice === current;
            btn.classList.toggle('is-active', active);
            btn.setAttribute('aria-pressed', active ? 'true' : 'false');
        });
    }
    templateButtons.forEach(function (btn) {
        btn.addEventListener('click', function () {
            drpSetTemplate(btn.dataset.templateChoice);
            markActiveTemplate();
        });
    });
    markActiveTemplate();

    const swatches = document.querySelectorAll('.ds-swatch');
    swatches.forEach(function (swatch) {
        swatch.addEventListener('click', function () {
            drpSetBrand(swatch.dataset.primary, swatch.dataset.accent);
            swatches.forEach(function (s) { s.classList.toggle('is-active', s === swatch); });
        });
    });

    document.getElementById('ds-theme-toggle').addEventListener('click', toggleTheme);

    const loadingBtn = document.getElementById('ds-loading-btn');
    loadingBtn.addEventListener('click', function () {
        if (loadingBtn.disabled) return;
        loadingBtn.disabled = true;
        loadingBtn.querySelector('.spinner-border').classList.remove('d-none');
        loadingBtn.querySelector('.ds-btn-text').textContent = 'Saving...';
        setTimeout(function () {
            loadingBtn.disabled = false;
            loadingBtn.querySelector('.spinner-border').classList.add('d-none');
            loadingBtn.querySelector('.ds-btn-text').textContent = 'Save changes';
        }, 1500);
    });
}
