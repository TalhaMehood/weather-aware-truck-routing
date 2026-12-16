"""One shared HTTP session for the third-party APIs, with clear errors."""

from __future__ import annotations

import threading
from typing import Any

import requests
from django.conf import settings
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry


class UpstreamError(Exception):
    """A third-party service failed or answered with something unusable."""

    def __init__(self, service: str, message: str):
        super().__init__(message)
        self.service = service
        self.message = message


_lock = threading.Lock()
_session: requests.Session | None = None


def session() -> requests.Session:
    global _session
    with _lock:
        if _session is None:
            s = requests.Session()
            s.headers["User-Agent"] = settings.HTTP_USER_AGENT
            retry = Retry(
                total=2,
                backoff_factor=0.6,
                status_forcelist=(429, 502, 503, 504),
                allowed_methods=("GET",),
                raise_on_status=False,  # return the last response so its reason reaches the user
                respect_retry_after_header=False,  # never park a request for a minute
            )
            adapter = HTTPAdapter(pool_maxsize=8, max_retries=retry)
            s.mount("https://", adapter)
            s.mount("http://", adapter)
            _session = s
        return _session


def get_json(service: str, url: str, params: dict[str, Any] | None = None, timeout: float = 15) -> Any:
    try:
        response = session().get(url, params=params, timeout=timeout)
    except requests.RequestException as exc:
        raise UpstreamError(service, f"Could not reach {service} ({exc.__class__.__name__}).") from exc

    if response.status_code == 429:
        raise UpstreamError(service, f"{service} is rate limiting requests right now. Wait a minute and try again.")
    if response.status_code != 200:
        reason = ""
        try:
            body = response.json()
            reason = body.get("reason") or body.get("message") or ""
        except ValueError:
            pass
        detail = f": {reason}" if reason else ""
        raise UpstreamError(service, f"{service} answered HTTP {response.status_code}{detail}")

    try:
        return response.json()
    except ValueError as exc:
        raise UpstreamError(service, f"{service} sent a response that is not JSON.") from exc
