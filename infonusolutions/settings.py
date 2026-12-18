"""
Django settings for the Infonusolutions Billing & GST POS (PWA) project.

Everything that differs between a laptop and a live server — secret key,
debug flag, allowed hosts and the SMTP/Gmail credentials — is read from the
environment, with an optional `.env` file next to `manage.py` loaded
automatically. The same `.env` therefore works for `manage.py runserver`
locally and for the PythonAnywhere WSGI worker (see README §13).
"""
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


def _parse_dotenv(path: Path) -> dict:
    """Minimal `.env` reader: `KEY=value`, optional `export `, `#` comments.

    Read-only — returns the parsed mapping and never touches `os.environ`.
    `utf-8-sig` tolerates the BOM Windows Notepad puts in front of the first key.
    """
    try:
        lines = path.read_text(encoding="utf-8-sig").splitlines()
    except OSError:
        return {}
    out = {}
    for raw in lines:
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        if line.startswith("export "):
            line = line[7:].strip()
        key, _, value = line.partition("=")
        key, value = key.strip(), value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        if key:
            # Gmail shows an App Password as "abcd efgh ijkl mnop" — those
            # spaces are a display artefact and break AUTH LOGIN if kept.
            if key == "EMAIL_HOST_PASSWORD":
                value = "".join(value.split())
            out[key] = value
    return out


def _load_dotenv(path: Path) -> None:
    """Apply the `.env` file on top of the process environment.

    Real environment variables always win over the file, so shell exports
    (used by the local SMTP-sink test runs) still override its contents.
    """
    for key, value in _parse_dotenv(path).items():
        if key not in os.environ:
            os.environ[key] = value


# The single place the app looks for its `.env` (the folder holding manage.py),
# the keys that file supplied when the worker started, and a read-only re-reader
# so the Settings page can explain *why* SMTP is off (never printing a secret).
DOTENV_PATH = BASE_DIR / ".env"
_load_dotenv(DOTENV_PATH)
DOTENV_KEYS = frozenset(_parse_dotenv(DOTENV_PATH))


def read_dotenv_keys(path=None) -> dict:
    """Current `.env` contents, re-read on demand (does not mutate os.environ)."""
    return _parse_dotenv(Path(path) if path else DOTENV_PATH)


def _env_bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() not in ("0", "false", "no", "off")


def _env_list(name: str, default: list) -> list:
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    return [part.strip() for part in raw.split(",") if part.strip()]


SECRET_KEY = (
    os.environ.get("DJANGO_SECRET_KEY")
    or os.environ.get("SECRET_KEY")
    or "django-insecure-infonusolutions-billing-pwa-dev-key-change-in-production"
)
DEBUG = _env_bool("DJANGO_DEBUG", True)

# Dev stays wide open (`*`); production defaults to the PythonAnywhere
# subdomain pattern plus the real domain — override with DJANGO_ALLOWED_HOSTS.
if DEBUG:
    ALLOWED_HOSTS = _env_list("DJANGO_ALLOWED_HOSTS", ["*"])
else:
    ALLOWED_HOSTS = _env_list(
        "DJANGO_ALLOWED_HOSTS",
        [
            "localhost",
            "127.0.0.1",
            ".pythonanywhere.com",
            "infonusolutions.com",
            "www.infonusolutions.com",
        ],
    )

if not DEBUG:
    # Django needs scheme + host for cross-origin POSTs served over HTTPS
    # (PythonAnywhere serves https://<you>.pythonanywhere.com).
    CSRF_TRUSTED_ORIGINS = []
    for _host in ALLOWED_HOSTS:
        if _host == "*":
            continue
        if _host.startswith("."):
            CSRF_TRUSTED_ORIGINS += [f"https://{_host}", f"https://*{_host}"]
        else:
            CSRF_TRUSTED_ORIGINS.append(f"https://{_host}")
    # TLS terminates at PythonAnywhere's proxy; tell Django so
    # request.is_secure() (and the PWA's secure-context checks) are correct.
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_HSTS_SECONDS = 3600  # 1 hour — long enough to be useful, safe to start with
    # Deliberate exceptions to `manage.py check --deploy`:
    #   security.W008 — PythonAnywhere's "Force HTTPS" slider redirects http→https
    #                   at the edge; redirecting again from Django can loop.
    #   security.W019 — X_FRAME_OPTIONS stays SAMEORIGIN because the invoice PDF
    #                   is embedded in our own <iframe> preview.
    #   security.W005/W021 — HSTS subdomain/preload flags are meaningless for a
    #                   single host (and wrong for a *.pythonanywhere.com
    #                   subdomain, which must not claim the parent domain).
    #   security.W009 stays visible on purpose: it disappears once
    #                   DJANGO_SECRET_KEY is set in .env (README §13 step 2).
    SILENCED_SYSTEM_CHECKS = ["security.W008", "security.W019",
                              "security.W005", "security.W021"]

# The invoice detail page embeds the GST PDF in an <iframe> preview, so the
# PDF may be framed by our own origin only — never by third-party sites.
X_FRAME_OPTIONS = "SAMEORIGIN"

# --------------------------------------------------------------------------- #
# Login — one operator account gates the whole app (billing/auth.py +
# billing/middleware.py). Override the credentials in `.env` if you like.
# --------------------------------------------------------------------------- #
APP_USERNAME = os.environ.get("LOGIN_USERNAME", "Kamesh")
APP_PASSWORD = os.environ.get("LOGIN_PASSWORD", "Javas1503")
# The operator login (billing.auth) is tried first; ModelBackend stays second so
# the Django admin (/admin/, superuser infonu) keeps working with real users.
AUTHENTICATION_BACKENDS = [
    "billing.auth.SiteAuthBackend",
    "django.contrib.auth.backends.ModelBackend",
]
LOGIN_URL = "/login/"
LOGIN_REDIRECT_URL = "/"

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.humanize",
    "billing",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "billing.middleware.LoginRequiredMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "infonusolutions.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "billing.context_processors.company",
            ],
        },
    },
]

WSGI_APPLICATION = "infonusolutions.wsgi.application"

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": BASE_DIR / "db.sqlite3",
    }
}

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "en-us"
TIME_ZONE = "Asia/Kolkata"
USE_I18N = True
USE_TZ = True

STATIC_URL = "/static/"
STATICFILES_DIRS = [BASE_DIR / "static"]
STATIC_ROOT = BASE_DIR / "staticfiles"

MEDIA_URL = "/media/"
MEDIA_ROOT = BASE_DIR / "media"

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# ----------------------------------------------------------------------------- #
# PWA
# ----------------------------------------------------------------------------- #
PWA_SERVICE_WORKER_PATH = BASE_DIR / "static" / "sw.js"

# ----------------------------------------------------------------------------- #
# Storage: WhiteNoise compresses static files in production.
# ----------------------------------------------------------------------------- #
if not DEBUG:
    STORAGES = {
        "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
        "staticfiles": {"BACKEND": "whitenoise.storage.CompressedStaticFilesStorage"},
    }

# ----------------------------------------------------------------------------- #
# E-mail — Reports → "E-mail bills (PDF attachments)" and Settings → "Send test
# e-mail".  Gmail setup (README §12): put these two lines in `.env`
#
#     EMAIL_HOST_USER=you@gmail.com
#     EMAIL_HOST_PASSWORD=<16-char App Password>     # Gmail → Security → 2-Step
#                                                    # Verification → App passwords
#
# With a login configured the submission server defaults to smtp.gmail.com:587
# with STARTTLS; without any credentials the backend is *console*, so every
# message is printed to the server terminal and nothing is ever lost silently.
# ----------------------------------------------------------------------------- #
EMAIL_HOST_USER = os.environ.get("EMAIL_HOST_USER", "").strip()
EMAIL_HOST_PASSWORD = os.environ.get("EMAIL_HOST_PASSWORD", "").strip()
EMAIL_HOST = os.environ.get("EMAIL_HOST", "").strip() or (
    "smtp.gmail.com" if EMAIL_HOST_USER else ""
)
EMAIL_PORT = int(os.environ.get("EMAIL_PORT", "587"))
EMAIL_USE_TLS = _env_bool("EMAIL_USE_TLS", True)
# Socket timeout for SMTP. Must cover uploading several MB of base64 PDF
# attachments over a throttled Gmail connection — 20s proved too short and
# raised "Server not connected" mid-DATA (README §12).
EMAIL_TIMEOUT = int(os.environ.get("EMAIL_TIMEOUT", "300"))
# Gmail rejects a From address that is neither the logged-in account nor one
# of its verified aliases, so default to the login itself when it is a Gmail
# address; Company Settings → "Default from e-mail" can still override this.
DEFAULT_FROM_EMAIL = (
    os.environ.get("DEFAULT_FROM_EMAIL", "").strip()
    or (EMAIL_HOST_USER if EMAIL_HOST_USER.lower().endswith("@gmail.com") else "")
    or "billing@infonusolutions.com"
)
EMAIL_BACKEND = (
    "django.core.mail.backends.smtp.EmailBackend"
    if EMAIL_HOST
    else "django.core.mail.backends.console.EmailBackend"
)
