from .base import *  # noqa: F401,F403

DEBUG = True
SECRET_KEY = SECRET_KEY or 'dev-only-insecure-key'  # noqa: F405
ALLOWED_HOSTS = ['*']
CSRF_TRUSTED_ORIGINS = ['https://*.v0.build', 'https://*.vusercontent.net']

# The v0 preview shows the app inside a cross-site iframe over HTTPS, so session and
# CSRF cookies must be SameSite=None; Secure there. Development only.
SESSION_COOKIE_SAMESITE = 'None'
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SAMESITE = 'None'
CSRF_COOKIE_SECURE = True
