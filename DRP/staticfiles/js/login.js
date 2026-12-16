let _csrf = null;
let _urlLogin = null;
let _urlDashboard = null;

function LoginInit(csrf, urlLogin, urlDashboard) {
    _csrf = csrf;
    _urlLogin = urlLogin;
    _urlDashboard = urlDashboard;

    // A form submit covers the button and the Enter key, including IME composition.
    document.getElementById('login-form').addEventListener('submit', function (e) {
        e.preventDefault();
        handleLogin();
    });

    const password = document.getElementById('inp-password');
    const reveal = document.getElementById('btn-reveal');
    reveal.addEventListener('click', function () {
        const showing = password.type === 'text';
        password.type = showing ? 'password' : 'text';
        reveal.setAttribute('aria-pressed', showing ? 'false' : 'true');
        reveal.setAttribute('aria-label', showing ? 'Show password' : 'Hide password');
    });
    password.addEventListener('keyup', function (event) {
        document.getElementById('caps-note').classList.toggle('d-none', !(event.getModifierState && event.getModifierState('CapsLock')));
    });
    password.addEventListener('blur', function () { document.getElementById('caps-note').classList.add('d-none'); });
}

function showError(msg) {
    const el = document.getElementById('alert-error');
    el.textContent = msg;
    el.classList.remove('d-none');
}

function hideError() {
    document.getElementById('alert-error').classList.add('d-none');
}

function setLoading(isLoading) {
    const btn = document.getElementById('btn-login');
    btn.disabled = isLoading;
    btn.querySelector('.spinner-border').classList.toggle('d-none', !isLoading);
    btn.querySelector('.btn-text').textContent = isLoading ? 'Signing in...' : 'Sign in';
}

async function handleLogin() {
    const btn = document.getElementById('btn-login');
    if (btn.disabled) return;

    hideError();
    const email = document.getElementById('inp-email').value.trim().toLowerCase();
    const password = document.getElementById('inp-password').value;

    if (!email || !password) {
        showError('Please enter your email and password.');
        return;
    }

    setLoading(true);
    const [ok, result] = await callApi('POST', _urlLogin, { email, password }, _csrf);

    if (!ok || !result || !result.success) {
        setLoading(false);
        showError((result && result.error) || (typeof result === 'string' ? result : 'Sign in failed. Please try again.'));
        return;
    }

    window.location.href = _urlDashboard;
}
