// Theme (light/dark), visual template and organization brand colours.
// Attributes live on <html>: data-theme, data-bs-theme, data-template.
// Signed-in users' choices are saved on their account (see dashboard.js); for visitors
// (login page, design system) the choice is kept in localStorage.

function drpApplyTheme(theme) {
    const root = document.documentElement;
    root.setAttribute('data-theme', theme);
    root.setAttribute('data-bs-theme', theme);
    document.dispatchEvent(new CustomEvent('drp:themechange', { detail: { theme } }));
}

function drpSetTheme(theme) {
    drpApplyTheme(theme);
    try { localStorage.setItem('drp-theme', theme); } catch (e) { /* storage unavailable */ }
}

function toggleTheme() {
    const current = document.documentElement.getAttribute('data-theme');
    drpSetTheme(current === 'dark' ? 'light' : 'dark');
}

function drpSetTemplate(template) {
    document.documentElement.setAttribute('data-template', template);
    try { localStorage.setItem('drp-template', template); } catch (e) { /* storage unavailable */ }
    document.dispatchEvent(new CustomEvent('drp:templatechange', { detail: { template } }));
}

// Live override of the brand colours (used by the design system preview and branding settings).
function drpSetBrand(primary, accent) {
    const style = document.documentElement.style;
    if (primary) style.setProperty('--drp-brand-primary', primary);
    if (accent) style.setProperty('--drp-brand-accent', accent);
}
