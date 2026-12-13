"""Django deployment settings loaded only inside the LAN image."""

import re
from ipaddress import IPv4Address

from django.core.exceptions import ImproperlyConfigured

from .settings import *  # noqa: F403
from .settings import REST_FRAMEWORK as base_rest_framework
from .settings import required

host = required("MAMS_HOST")
try:
    IPv4Address(host)
except ValueError:
    label = r"[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?"
    if len(host) > 253 or not re.fullmatch(rf"{label}(?:\.{label})*", host):
        raise ImproperlyConfigured("MAMS_HOST must be a bare DNS hostname or IPv4 address.")

DEBUG = False
ALLOWED_HOSTS = [host]
CSRF_TRUSTED_ORIGINS = [f"https://{host}"]
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SECURE_SSL_REDIRECT = True
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
SECURE_HSTS_SECONDS = 86400
# Only Caddy can reach the published HTTP application path. It supplies the client address.
REST_FRAMEWORK = {**base_rest_framework, "NUM_PROXIES": 1}
