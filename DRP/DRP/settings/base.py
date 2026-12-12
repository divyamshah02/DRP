import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent.parent


def env_list(name, default=''):
    return [item.strip() for item in os.environ.get(name, default).split(',') if item.strip()]


# ---------------------------------------------------------------------------
# Deployment
# ---------------------------------------------------------------------------
# saas      -> many organizations share this install (resolved by subdomain)
# dedicated -> one organization only, no multi-organization management
DRP_DEPLOYMENT_MODE = os.environ.get('DRP_DEPLOYMENT_MODE', 'saas')
if DRP_DEPLOYMENT_MODE not in ('saas', 'dedicated'):
    raise ValueError("DRP_DEPLOYMENT_MODE must be 'saas' or 'dedicated'.")
DRP_BASE_DOMAIN = os.environ.get('DRP_BASE_DOMAIN', 'localhost')

# Platform defaults. Organization settings override these in Step 2;
# a dedicated deployment uses them as its single organization's identity.
DRP_DEFAULT_BRANDING = {
    'name': os.environ.get('DRP_BRAND_NAME', 'DRP'),
    'tagline': os.environ.get('DRP_BRAND_TAGLINE', 'Dynamic Resource Platform'),
    'logo_url': os.environ.get('DRP_BRAND_LOGO_URL', ''),
    'primary': os.environ.get('DRP_BRAND_PRIMARY', '#0E6B6B'),
    'accent': os.environ.get('DRP_BRAND_ACCENT', '#F2A93B'),
    'template': os.environ.get('DRP_DEFAULT_TEMPLATE', 'modern'),
    'theme': os.environ.get('DRP_DEFAULT_THEME', 'light'),
}

# Visual templates available to organizations (see FrontEnd/static/css/templates/)
DRP_TEMPLATES = [
    {'key': 'modern', 'label': 'Modern'},
    {'key': 'elegant', 'label': 'Elegant'},
    {'key': 'classic', 'label': 'Old fashioned'},
    {'key': 'basic', 'label': 'Basic'},
]

# ---------------------------------------------------------------------------
# Core
# ---------------------------------------------------------------------------
SECRET_KEY = os.environ.get('DJANGO_SECRET_KEY')
DEBUG = False
ALLOWED_HOSTS = env_list('DJANGO_ALLOWED_HOSTS')

INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',

    'rest_framework',

    'UserDetail',
    'Organization',
    'AccessControl',
    'Inventory',
    'Procurement',
    'Sales',
    'Finance',
    'HR',
    'Production',
    'Core',
    'PlatformAdmin',
    'FrontEnd',
]

AUTH_USER_MODEL = 'UserDetail.User'

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'Organization.middleware.CurrentOrganizationMiddleware',
    'Core.audit.AuditMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

ROOT_URLCONF = 'DRP.urls'
WSGI_APPLICATION = 'DRP.wsgi.application'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
                'FrontEnd.context_processors.branding',
            ],
        },
    },
]

# ---------------------------------------------------------------------------
# Database: PostgreSQL when DB_NAME is set, otherwise local SQLite (dev only)
# ---------------------------------------------------------------------------
if os.environ.get('DB_NAME'):
    DATABASES = {
        'default': {
            'ENGINE': 'django.db.backends.postgresql',
            'NAME': os.environ['DB_NAME'],
            'USER': os.environ.get('DB_USER', ''),
            'PASSWORD': os.environ.get('DB_PASSWORD', ''),
            'HOST': os.environ.get('DB_HOST', 'localhost'),
            'PORT': os.environ.get('DB_PORT', '5432'),
        }
    }
else:
    DATABASES = {
        'default': {
            'ENGINE': 'django.db.backends.sqlite3',
            'NAME': BASE_DIR / 'db.sqlite3',
        }
    }

AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator'},
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'},
]

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

# ---------------------------------------------------------------------------
# Localization. Timezone, currency and formats are per-organization settings;
# these are only platform fallbacks.
# ---------------------------------------------------------------------------
LANGUAGE_CODE = 'en-us'
TIME_ZONE = 'UTC'
USE_I18N = True
USE_TZ = True

# ---------------------------------------------------------------------------
# Static and media
# ---------------------------------------------------------------------------
STATIC_URL = '/static/'
STATIC_ROOT = BASE_DIR / 'staticfiles'
MEDIA_URL = '/media/'
MEDIA_ROOT = BASE_DIR / 'media'

# ---------------------------------------------------------------------------
# Django REST Framework: JSON only. Authorization is done by utils.decorators
# so every API returns the same response structure.
# ---------------------------------------------------------------------------
REST_FRAMEWORK = {
    'DEFAULT_RENDERER_CLASSES': ['rest_framework.renderers.JSONRenderer'],
    'DEFAULT_PARSER_CLASSES': [
        'rest_framework.parsers.JSONParser',
        'rest_framework.parsers.MultiPartParser',
        'rest_framework.parsers.FormParser',
    ],
    'DEFAULT_AUTHENTICATION_CLASSES': ['rest_framework.authentication.SessionAuthentication'],
    'DEFAULT_PERMISSION_CLASSES': ['rest_framework.permissions.AllowAny'],
    'EXCEPTION_HANDLER': 'utils.exceptions.custom_exception_handler',
    'DEFAULT_THROTTLE_RATES': {'login': '10/min'},
}

# Uploads (logos, later documents). Per-file limits are enforced in serializers.
DATA_UPLOAD_MAX_MEMORY_SIZE = 10 * 1024 * 1024
FILE_UPLOAD_MAX_MEMORY_SIZE = 5 * 1024 * 1024

SESSION_COOKIE_HTTPONLY = True
X_FRAME_OPTIONS = 'SAMEORIGIN'
