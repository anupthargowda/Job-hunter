"""Shared HTTP helpers for all sources."""
from __future__ import annotations

import time
from datetime import datetime, timezone
from typing import Any, Optional

import requests

USER_AGENT = "job-scout/1.0 (personal job search; contact via GitHub)"
_last_call: dict[str, float] = {}


class SourceError(Exception):
    """Raised when a source can't be read; the run continues without it."""


def get_json(url: str, params: Optional[dict] = None, timeout: int = 30) -> Any:
    """GET a URL and return JSON, waiting at least 1 second between calls to the same host.

    A slow site gets one more try before it is reported as a problem.
    """
    host = url.split("/")[2]
    resp = None
    for attempt in (1, 2):
        wait = 1.0 - (time.time() - _last_call.get(host, 0))
        if wait > 0:
            time.sleep(wait)
        try:
            resp = requests.get(url, params=params, timeout=timeout,
                                headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
            break
        except requests.Timeout as exc:
            if attempt == 2:
                raise SourceError(f"{host}: no reply after two tries (timeout)") from exc
        except requests.RequestException as exc:
            raise SourceError(f"{host}: network error ({exc.__class__.__name__})") from exc
        finally:
            _last_call[host] = time.time()
    if resp.status_code == 404:
        raise SourceError(f"{host}: not found (404) - check the company slug")
    if resp.status_code >= 400:
        raise SourceError(f"{host}: HTTP {resp.status_code}")
    try:
        return resp.json()
    except ValueError as exc:
        raise SourceError(f"{host}: response was not JSON") from exc


def post_json(url: str, body: dict, timeout: int = 30) -> Any:
    """POST JSON and return JSON (same politeness rules as get_json)."""
    host = url.split("/")[2]
    wait = 1.0 - (time.time() - _last_call.get(host, 0))
    if wait > 0:
        time.sleep(wait)
    try:
        resp = requests.post(url, json=body, timeout=timeout,
                             headers={"User-Agent": USER_AGENT, "Accept": "application/json",
                                      "Content-Type": "application/json"})
    except requests.RequestException as exc:
        raise SourceError(f"{host}: network error ({exc.__class__.__name__})") from exc
    finally:
        _last_call[host] = time.time()
    if resp.status_code >= 400:
        raise SourceError(f"{host}: HTTP {resp.status_code}: {resp.text[:200]}")
    try:
        return resp.json()
    except ValueError as exc:
        raise SourceError(f"{host}: response was not JSON: {resp.text[:200]}") from exc


def parse_date(value: Any) -> Optional[datetime]:
    """Accept ISO strings, 'YYYY-MM-DD', or unix seconds / milliseconds."""
    if value in (None, ""):
        return None
    try:
        if isinstance(value, (int, float)) or (isinstance(value, str) and value.isdigit()):
            num = float(value)
            if num > 1e12:  # milliseconds
                num /= 1000
            return datetime.fromtimestamp(num, tz=timezone.utc)
        text = str(value).strip().replace("Z", "+00:00")
        dt = datetime.fromisoformat(text)
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except (ValueError, OSError, OverflowError):
        return None
