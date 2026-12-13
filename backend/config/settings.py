import json
import os
from pathlib import Path
from urllib.parse import quote

from django.core.exceptions import ImproperlyConfigured
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR.parent / ".env")


def required(name):
    value = os.environ.get(name)
    if not value:
        raise ImproperlyConfigured(f"{name} must be set in the environment")
    return value


SECRET_KEY = required("DJANGO_SECRET_KEY")
DEBUG = os.getenv("DJANGO_DEBUG", "false").lower() == "true"
ALLOWED_HOSTS = os.getenv("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1").split(",")
CSRF_TRUSTED_ORIGINS = list(filter(None, os.getenv("DJANGO_CSRF_TRUSTED_ORIGINS", "").split(",")))
INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "rest_framework",
    "apps.core",
    "apps.users",
    "apps.assets",
    "apps.projects",
    "apps.security",
]
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.locale.LocaleMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "apps.security.middleware.SecurityAuditMiddleware",
]
ROOT_URLCONF = "config.urls"
TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ]
        },
    }
]
WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": required("POSTGRES_DB"),
        "USER": required("POSTGRES_USER"),
        "PASSWORD": required("POSTGRES_PASSWORD"),
        "HOST": os.getenv("POSTGRES_HOST", "127.0.0.1"),
        "PORT": os.getenv("POSTGRES_PORT", "5432"),
        "CONN_MAX_AGE": 60,
        "OPTIONS": {"connect_timeout": 3},
    }
}
AUTH_USER_MODEL = "users.User"
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]
LANGUAGE_CODE = "ar"
LANGUAGES = [("ar", "العربية"), ("en", "English")]
TIME_ZONE = os.getenv("TIME_ZONE", "Africa/Cairo")
USE_I18N = True
USE_TZ = True
STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
# No public media URL route. Authenticated streaming is implemented in Phase 4.
MEDIA_ROOT = Path(os.getenv("MEDIA_ROOT", str(BASE_DIR.parent / ".runtime" / "media")))
if not MEDIA_ROOT.is_absolute():
    MEDIA_ROOT = BASE_DIR.parent / MEDIA_ROOT
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": ["rest_framework.authentication.SessionAuthentication"],
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.IsAuthenticated"],
    "DEFAULT_PAGINATION_CLASS": "rest_framework.pagination.PageNumberPagination",
    "PAGE_SIZE": 50,
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
    "DEFAULT_THROTTLE_RATES": {"login": "10/min"},
    "NUM_PROXIES": 0,
    "EXCEPTION_HANDLER": "apps.users.exceptions.api_exception_handler",
}
REDIS_URL = (
    f"redis://:{quote(required('REDIS_PASSWORD'), safe='')}@"
    f"{os.getenv('REDIS_HOST', '127.0.0.1')}:{os.getenv('REDIS_PORT', '6379')}/0"
)
CELERY_BROKER_URL = REDIS_URL
CELERY_RESULT_BACKEND = REDIS_URL.rsplit("/", 1)[0] + "/1"
CELERY_ACCEPT_CONTENT = ["json"]
CELERY_TASK_SERIALIZER = "json"
CELERY_RESULT_SERIALIZER = "json"
CELERY_TIMEZONE = TIME_ZONE
CELERY_BROKER_CONNECTION_RETRY_ON_STARTUP = True
CELERY_TASK_TRACK_STARTED = True
CELERY_RESULT_EXPIRES = 3600
CELERY_BEAT_SCHEDULE = {
    "data-protection-hourly": {"task": "apps.security.tasks.protection_tick", "schedule": 3600.0},
    "calendar-reminders-and-capture-links": {
        "task": "apps.projects.tasks.automation_tick",
        "schedule": 600.0,
    },
}
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SECURE = os.getenv("DJANGO_COOKIE_SECURE", "false").lower() == "true"
CSRF_COOKIE_SECURE = SESSION_COOKIE_SECURE
X_FRAME_OPTIONS = "DENY"
BACKUP_ROOT = os.getenv("BACKUP_ROOT", "")
BACKUP_STORAGE_SENTINEL = os.getenv("BACKUP_STORAGE_SENTINEL", "")
BACKUP_RETENTION_DAYS = max(1, int(os.getenv("BACKUP_RETENTION_DAYS", "30")))
BACKUP_COMMAND_TIMEOUT = int(os.getenv("BACKUP_COMMAND_TIMEOUT", "1800"))
STORAGE_ALERT_PERCENT = min(100, max(1, int(os.getenv("STORAGE_ALERT_PERCENT", "85"))))
_native_pg = BASE_DIR.parent / ".runtime/postgresql-test/pgsql/bin"
PG_DUMP_BINARY = os.getenv(
    "PG_DUMP_BINARY",
    str(_native_pg / "pg_dump.exe") if (_native_pg / "pg_dump.exe").exists() else "pg_dump",
)
PG_RESTORE_BINARY = os.getenv(
    "PG_RESTORE_BINARY",
    str(_native_pg / "pg_restore.exe")
    if (_native_pg / "pg_restore.exe").exists()
    else "pg_restore",
)
CSRF_COOKIE_HTTPONLY = True
X_FRAME_OPTIONS = "DENY"

# Private local storage by default. Point MEDIA_ROOT to a mounted NAS directory when available.
MEDIA_REQUIRE_EXISTING_ROOT = os.getenv("MEDIA_REQUIRE_EXISTING_ROOT", "false").lower() == "true"
MEDIA_STORAGE_SENTINEL = os.getenv("MEDIA_STORAGE_SENTINEL", "")
MEDIA_MAX_FILE_BYTES = int(os.getenv("MEDIA_MAX_FILE_BYTES", str(20 * 1024**3)))
MEDIA_MAX_DIRECT_BYTES = int(os.getenv("MEDIA_MAX_DIRECT_BYTES", str(256 * 1024**2)))
MEDIA_MAX_BULK_BYTES = int(os.getenv("MEDIA_MAX_BULK_BYTES", str(1024**3)))
MEDIA_MAX_BULK_FILES = int(os.getenv("MEDIA_MAX_BULK_FILES", "20"))
MEDIA_CHUNK_BYTES = int(os.getenv("MEDIA_CHUNK_BYTES", str(8 * 1024**2)))
MEDIA_UPLOAD_TTL_HOURS = int(os.getenv("MEDIA_UPLOAD_TTL_HOURS", "24"))
MEDIA_MAX_OPEN_UPLOADS = int(os.getenv("MEDIA_MAX_OPEN_UPLOADS", "20"))
MEDIA_IMPORT_ROOTS = json.loads(os.getenv("MEDIA_IMPORT_ROOTS", "{}"))
FOLDER_IMPORT_WORKSPACE = Path(
    os.getenv("FOLDER_IMPORT_WORKSPACE", str(BASE_DIR.parent / ".runtime" / "folder-import"))
)
MEDIA_IMPORT_MAX_FILES = int(os.getenv("MEDIA_IMPORT_MAX_FILES", "10000"))
MEDIA_FORMATS = json.loads(
    os.getenv(
        "MEDIA_FORMATS",
        json.dumps(
            {
                "image": [".jpg", ".jpeg", ".png", ".webp", ".tif", ".tiff", ".bmp", ".gif"],
                "video": [".mp4", ".m4v", ".mov", ".mkv", ".webm", ".avi", ".mxf"],
                "audio": [".mp3", ".wav", ".flac", ".aac", ".m4a", ".ogg"],
                "project_file": [".psd", ".psb", ".prproj", ".aep", ".drp"],
            }
        ),
    )
)
FFMPEG_BINARY = os.getenv("FFMPEG_BINARY", "ffmpeg")
FFPROBE_BINARY = os.getenv("FFPROBE_BINARY", "ffprobe")
MEDIA_PROBE_TIMEOUT = int(os.getenv("MEDIA_PROBE_TIMEOUT", "30"))
MEDIA_PROCESS_TIMEOUT = int(os.getenv("MEDIA_PROCESS_TIMEOUT", "120"))
MEDIA_TASK_SOFT_TIMEOUT = int(os.getenv("MEDIA_TASK_SOFT_TIMEOUT", "900"))
MEDIA_TASK_TIME_LIMIT = int(os.getenv("MEDIA_TASK_TIME_LIMIT", "960"))
FILE_UPLOAD_HANDLERS = ["apps.assets.upload_handlers.BoundedTemporaryUploadHandler"]
DATA_UPLOAD_MAX_NUMBER_FILES = MEDIA_MAX_BULK_FILES
DATA_UPLOAD_MAX_MEMORY_SIZE = 1024 * 1024
CELERY_BROKER_CONNECTION_TIMEOUT = 3
CELERY_BROKER_TRANSPORT_OPTIONS = {
    "socket_connect_timeout": 2,
    "socket_timeout": 2,
    "max_retries": 0,
}
