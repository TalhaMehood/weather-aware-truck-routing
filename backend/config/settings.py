"""Django settings. Everything that changes between machines comes from the environment."""

import os
import secrets
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
FRONTEND_DIST = BASE_DIR.parent / "frontend" / "dist"


def env_bool(name: str, default: bool) -> bool:
    return os.environ.get(name, str(default)).strip().lower() in {"1", "true", "yes", "on"}


DEBUG = env_bool("DJANGO_DEBUG", False)
# The app keeps no users, sessions or signed data, so a random key per process is
# safe when none is configured. Set DJANGO_SECRET_KEY to pin one.
SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY") or secrets.token_urlsafe(50)

ALLOWED_HOSTS = [h.strip() for h in os.environ.get("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1").split(",") if h.strip()]
if os.environ.get("RENDER_EXTERNAL_HOSTNAME"):
    ALLOWED_HOSTS.append(os.environ["RENDER_EXTERNAL_HOSTNAME"])
if os.environ.get("RAILWAY_PUBLIC_DOMAIN"):
    # Railway's health checker calls from its own host name.
    ALLOWED_HOSTS += [os.environ["RAILWAY_PUBLIC_DOMAIN"], "healthcheck.railway.app"]
CSRF_TRUSTED_ORIGINS = [
    f"https://{h}" for h in ALLOWED_HOSTS if h not in {"localhost", "127.0.0.1", "healthcheck.railway.app"}
]

INSTALLED_APPS = [
    "rest_framework",
    "routing",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.middleware.common.CommonMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"
TEMPLATES = []
DATABASES = {}  # the app is stateless; nothing is stored

CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
        "LOCATION": "truck-routing",
        "OPTIONS": {"MAX_ENTRIES": 20000},
    }
}

USE_TZ = True
TIME_ZONE = "UTC"

# No Django static files: the built React app is served from the site root by WhiteNoise.
STATIC_URL = "/static/"
STATIC_ROOT = None
WHITENOISE_ROOT = FRONTEND_DIST if FRONTEND_DIST.exists() else None
WHITENOISE_INDEX_FILE = True


def _hashed_asset(path: str, url: str) -> bool:
    # Vite puts a content hash in every file name under /assets/, so they never change.
    return url.startswith("/assets/")


WHITENOISE_IMMUTABLE_FILE_TEST = _hashed_asset

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [],
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.AllowAny"],
    "UNAUTHENTICATED_USER": None,
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
    "DEFAULT_THROTTLE_CLASSES": ["rest_framework.throttling.AnonRateThrottle"],
    "DEFAULT_THROTTLE_RATES": {"anon": os.environ.get("API_RATE_LIMIT", "60/min")},
    "EXCEPTION_HANDLER": "routing.views.exception_handler",
}

# --- Third-party services ----------------------------------------------------
# osrm | fixture   (fixture = recorded Dallas to Denver routes, works offline)
ROUTING_PROVIDER = os.environ.get("ROUTING_PROVIDER", "osrm")
OSRM_BASE_URL = os.environ.get("OSRM_BASE_URL", "https://router.project-osrm.org")
OSRM_MIN_INTERVAL_S = float(os.environ.get("OSRM_MIN_INTERVAL_S", "1.0"))
# open-meteo | demo   (demo = made-up storm, clearly labelled in the UI)
WEATHER_PROVIDER = os.environ.get("WEATHER_PROVIDER", "open-meteo")
WEATHER_BATCH_SIZE = int(os.environ.get("WEATHER_BATCH_SIZE", "100"))
# photon | demo
GEOCODER = os.environ.get("GEOCODER", "photon")
HTTP_USER_AGENT = os.environ.get(
    "HTTP_USER_AGENT", "weather-aware-truck-routing/1.0 (take-home demo; github.com/talhamehmood)"
)

# --- Trip assumptions -----------------------------------------------------------
TRUCK_MAX_SPEED_MPH = float(os.environ.get("TRUCK_MAX_SPEED_MPH", "65"))
MAX_LOAD_LB = 80_000

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "root": {"handlers": ["console"], "level": os.environ.get("LOG_LEVEL", "INFO")},
}

if not DEBUG:
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    SECURE_CONTENT_TYPE_NOSNIFF = True
