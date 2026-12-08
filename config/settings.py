"""
Django settings for the APEC Water ERP.

Every value that differs between computers (secret key, debug, database,
file folders, hosts) is read from environment variables through
config/env.py. Copy .env.example to .env for local development.

For more information on this file, see
https://docs.djangoproject.com/en/5.2/topics/settings/

For the full list of settings and their values, see
https://docs.djangoproject.com/en/5.2/ref/settings/
"""

from pathlib import Path

from .env import get_bool, get_int, get_list, get_str, load_env_file

# Build paths inside the project like this: BASE_DIR / 'subdir'.
BASE_DIR = Path(__file__).resolve().parent.parent

# Read the optional .env file (development convenience; see config/env.py).
load_env_file(BASE_DIR / '.env')


# --- Core security settings -------------------------------------------------
# DEBUG is OFF unless DJANGO_DEBUG=1 is set. Forgetting the variable on a
# server therefore gives the safe choice, not the dangerous one.
DEBUG = get_bool('DJANGO_DEBUG', default=False)

# There is no fallback secret key: the app refuses to start without one.
SECRET_KEY = get_str('DJANGO_SECRET_KEY')

ALLOWED_HOSTS = get_list('DJANGO_ALLOWED_HOSTS', default='localhost,127.0.0.1')
CSRF_TRUSTED_ORIGINS = get_list('DJANGO_CSRF_TRUSTED_ORIGINS')


# Application definition

INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    # Our modules (see docs/architecture/MODULE_GUIDE.md)
    'accounts',
    'branches',
    'dashboard',
    'inventory',
    'purchasing',
    'transfers',
    'customers',
    'sales',
    'expenses',
    'reports',
    'audit',
]

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

ROOT_URLCONF = 'config.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [BASE_DIR / 'templates'],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
            ],
        },
    },
]

WSGI_APPLICATION = 'config.wsgi.application'


# Database: PostgreSQL in every environment (docs/development/DECISIONS.md D-06).
# Moving the database to another server only means changing DB_HOST.
DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.postgresql',
        'NAME': get_str('DB_NAME'),
        'USER': get_str('DB_USER'),
        'PASSWORD': get_str('DB_PASSWORD'),
        'HOST': get_str('DB_HOST', default='localhost'),
        'PORT': get_str('DB_PORT', default='5432'),
        # Keep connections open for a minute instead of reconnecting per request.
        'CONN_MAX_AGE': get_int('DB_CONN_MAX_AGE', default=60),
    }
}


# Password validation
# https://docs.djangoproject.com/en/5.2/ref/settings/#auth-password-validators

AUTH_PASSWORD_VALIDATORS = [
    {
        'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator',
    },
]


# Internationalization
# https://docs.djangoproject.com/en/5.2/topics/i18n/

LANGUAGE_CODE = 'en-us'

TIME_ZONE = 'Asia/Dhaka'

USE_I18N = True

USE_TZ = True


# --- Files ------------------------------------------------------------------
# Static files (CSS, JavaScript, images that are part of the code).
STATIC_URL = 'static/'
STATICFILES_DIRS = [BASE_DIR / 'static']
# Where `collectstatic` copies them for the web server (Nginx) to serve.
STATIC_ROOT = get_str('DJANGO_STATIC_ROOT', default=str(BASE_DIR / 'staticfiles'))

# Uploaded files (none in the MVP yet). Kept separate from the code so the
# folder can move to a bigger disk or object storage by changing settings only.
# See docs/deployment/STORAGE_MANAGEMENT.md.
MEDIA_URL = 'media/'
MEDIA_ROOT = get_str('DJANGO_MEDIA_ROOT', default=str(BASE_DIR / 'media'))

STORAGES = {
    'default': {'BACKEND': 'django.core.files.storage.FileSystemStorage'},
    'staticfiles': {'BACKEND': 'django.contrib.staticfiles.storage.StaticFilesStorage'},
}

# Default primary key field type
# https://docs.djangoproject.com/en/5.2/ref/settings/#default-auto-field

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'


# Our own User model (must be set before the first migration is ever run)
AUTH_USER_MODEL = 'accounts.User'

# Behind Nginx every request seems to come from 127.0.0.1. With this on, the
# real visitor address is taken from the X-Real-IP header that our Nginx
# config sets (deploy/nginx-apec-erp.conf). Leave it off without Nginx, or
# anyone could fake their address in the audit log.
BEHIND_PROXY = get_bool('DJANGO_BEHIND_PROXY', default=False)

LOGIN_URL = 'login'
LOGIN_REDIRECT_URL = 'dashboard'
LOGOUT_REDIRECT_URL = 'login'


# --- Extra protection when running for real users (DEBUG off) ---------------
# These only make sense behind HTTPS. Set DJANGO_SECURE_SSL=0 to test a
# production-like setup locally without HTTPS.
if not DEBUG:
    _use_https = get_bool('DJANGO_SECURE_SSL', default=True)
    SECURE_SSL_REDIRECT = _use_https
    SESSION_COOKIE_SECURE = _use_https
    CSRF_COOKIE_SECURE = _use_https
    # HSTS tells browsers "always use HTTPS". Start small; raise to 31536000
    # (one year) once HTTPS has worked reliably for a while.
    SECURE_HSTS_SECONDS = get_int('DJANGO_HSTS_SECONDS', default=3600 if _use_https else 0)
    SECURE_HSTS_INCLUDE_SUBDOMAINS = False
    # Needed when Nginx terminates HTTPS and forwards to Gunicorn.
    SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
