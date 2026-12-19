"""Minimal, stdlib-only Modrinth v2 API client."""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Callable

from . import __version__

DEFAULT_BASE_URL = "https://api.modrinth.com/v2"
DEFAULT_USER_AGENT = f"skyblock-mrpack/{__version__} (+https://github.com/skyblock-retro-mrpack)"


class ModrinthAPIError(RuntimeError):
    """Raised when a Modrinth API request fails."""

    def __init__(self, message: str, *, status_code: int | None = None, url: str | None = None):
        super().__init__(message)
        self.status_code = status_code
        self.url = url


class ModrinthClient:
    """HTTP client for the Modrinth v2 REST API."""

    def __init__(
        self,
        *,
        base_url: str = DEFAULT_BASE_URL,
        user_agent: str = DEFAULT_USER_AGENT,
        timeout: float = 20.0,
        max_retries: int = 3,
        retry_backoff: float = 0.5,
        http_get: Callable[[str, dict[str, str], float], Any] | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.user_agent = user_agent
        self.timeout = timeout
        self.max_retries = max_retries
        self.retry_backoff = retry_backoff
        self._http_get = http_get

    def _fetch_json(self, path: str, params: dict[str, str] | None = None) -> Any:
        url = f"{self.base_url}/{path.lstrip('/')}"
        if params:
            url = f"{url}?{urllib.parse.urlencode(params)}"
        headers = {
            "User-Agent": self.user_agent,
            "Accept": "application/json",
        }

        if self._http_get is not None:
            return self._http_get(url, headers, self.timeout)

        last_err: Exception | None = None
        for attempt in range(self.max_retries):
            req = urllib.request.Request(url, headers=headers)
            try:
                with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                    return json.loads(resp.read().decode("utf-8"))
            except urllib.error.HTTPError as exc:
                last_err = exc
                if exc.code in (429, 500, 502, 503, 504) and attempt + 1 < self.max_retries:
                    time.sleep(self.retry_backoff * (2**attempt))
                    continue
                raise ModrinthAPIError(
                    f"Modrinth API HTTP {exc.code} for {url}: {exc.reason}",
                    status_code=exc.code,
                    url=url,
                ) from exc
            except (urllib.error.URLError, TimeoutError) as exc:
                last_err = exc
                if attempt + 1 < self.max_retries:
                    time.sleep(self.retry_backoff * (2**attempt))
                    continue
                raise ModrinthAPIError(
                    f"Modrinth API request failed for {url}: {exc}",
                    url=url,
                ) from exc

        raise ModrinthAPIError(f"Modrinth API request failed for {url}: {last_err}", url=url)

    def get_project(self, slug_or_id: str) -> dict[str, Any]:
        """Fetch project metadata by slug or project ID."""
        quoted = urllib.parse.quote(slug_or_id, safe="")
        data = self._fetch_json(f"project/{quoted}")
        if not isinstance(data, dict):
            raise ModrinthAPIError(f"Unexpected project payload for {slug_or_id!r}")
        return data

    def get_project_versions(
        self,
        slug_or_id: str,
        *,
        game_versions: list[str] | None = None,
        loaders: list[str] | None = None,
    ) -> list[dict[str, Any]]:
        """Fetch project versions, optionally filtered by game_versions and loaders."""
        quoted = urllib.parse.quote(slug_or_id, safe="")
        params: dict[str, str] = {}
        if game_versions:
            params["game_versions"] = json.dumps(game_versions)
        if loaders:
            params["loaders"] = json.dumps(loaders)
        data = self._fetch_json(f"project/{quoted}/version", params=params or None)
        if not isinstance(data, list):
            raise ModrinthAPIError(f"Unexpected versions payload for {slug_or_id!r}")
        return data
