"""GLP API token acquisition, shared by all four coordinators (data, live,
machine and settings) and the `/api/glp/*` proxy views (#67).

Previously each coordinator fetched and cached the token itself, and every
other caller (other coordinators, select.py, orders_api.py, __init__.py's
service handlers) reached into `GlpDataCoordinator._headers` directly. That
private attribute was only populated after the data coordinator's first
successful `_async_update_data()` run, making auth acquisition an implicit
timing dependency between all four coordinators. `GlpAuth` decouples that:
it is constructed once per config entry and lazily fetches+caches the token
on first use, independent of any particular coordinator's update cycle.

It is also the single place that writes through the API: `request()` retries
once with a freshly fetched token when the cached one is rejected, so an app
reinstall or a restore with a new token no longer leaves every control
answering 401 until Home Assistant restarts. `reject_if_unauthorized()` gives
the read paths of all four coordinators the same recovery: any request that
comes back 401 drops the cached token, so the next poll fetches a fresh one
(#390).
"""
from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any, NoReturn

import aiohttp
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.update_coordinator import UpdateFailed

from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)

# The errors a read from the GLP app can raise: connection/HTTP errors (incl.
# raise_for_status and a wrong content type), timeouts and a body that is not JSON.
GLP_READ_ERRORS = (aiohttp.ClientError, TimeoutError, ValueError)


def request_error(err: aiohttp.ClientError | TimeoutError) -> HomeAssistantError:
    """Translated error for a failed GLP request, without the raw error text (#433, #435).

    An HTTP error status becomes `app_request_rejected` with that status, anything
    else (connection error, timeout) `app_unreachable`. Raise it with `from err`."""
    if isinstance(err, aiohttp.ClientResponseError):
        return HomeAssistantError(
            translation_domain=DOMAIN,
            translation_key="app_request_rejected",
            translation_placeholders={"status": str(err.status)},
        )
    return HomeAssistantError(translation_domain=DOMAIN, translation_key="app_unreachable")


class GlpAuth:
    """Lazily fetches and caches the GLP `X-GLP-Token` auth header.

    Constructed once per config entry and shared across all four coordinators
    (data, live, machine, settings) and the `/api/glp/*` proxy views (see
    `__init__.py`), so the token is fetched independently of any particular
    coordinator's update cycle and only ever requested once per HA runtime
    (until the app hands out a new token, see `invalidate()`).
    """

    def __init__(self, session: aiohttp.ClientSession, url: str) -> None:
        self._session = session
        self._url = url.rstrip("/")
        self._cached_headers: dict[str, str] = {}
        self._lock = asyncio.Lock()

    async def headers(self) -> dict[str, str]:
        """Return the cached `X-GLP-Token` header, fetching it first if
        this is the first call or the previous fetch didn't yield a token.

        The lock keeps parallel first calls from each requesting a token;
        the cache is re-checked inside it so only the winner fetches."""
        if not self._cached_headers:
            async with self._lock:
                if not self._cached_headers:
                    await self._fetch()
        return self._cached_headers

    def invalidate(self) -> None:
        """Drop the cached header so the next request fetches a new token."""
        self._cached_headers = {}

    def reject_if_unauthorized(self, err: BaseException) -> bool:
        """Drop the cached header when *err* is the app rejecting our token.

        Returns True when *err* is a 401 `aiohttp.ClientResponseError`, so a
        coordinator can report the rejection instead of a plain outage."""
        if isinstance(err, aiohttp.ClientResponseError) and err.status == 401:
            self.invalidate()
            _LOGGER.info(
                "GLP rejected the API token (app reinstalled or restored) — fetching a new one"
            )
            return True
        return False

    def update_failed(self, err: Exception, *, machine: bool = False) -> UpdateFailed:
        """Translated `UpdateFailed` for a coordinator read that failed with *err* (#433).

        A 401 drops the cached token (see `reject_if_unauthorized`). The message never
        carries the raw error text; the raise site keeps the cause with `from err`.
        *machine* picks the text for reads that go through to the machine."""
        if self.reject_if_unauthorized(err):
            return UpdateFailed(translation_domain=DOMAIN, translation_key="token_rejected")
        if machine:
            return UpdateFailed(translation_domain=DOMAIN, translation_key="machine_unreachable")
        return UpdateFailed(translation_domain=DOMAIN, translation_key="app_unreachable")

    @asynccontextmanager
    async def request(self, method: str, path: str, **kwargs: Any) -> AsyncIterator[aiohttp.ClientResponse]:
        """Send a request with the cached token, once more with a fresh one on a 401.

        The token changes with an app reinstall or a restore."""
        for last_try in (False, True):
            async with self._session.request(
                method, f"{self._url}{path}", headers=await self.headers(), **kwargs
            ) as response:
                if response.status == 401:
                    self.invalidate()
                    if not last_try:
                        continue
                yield response
                return

    async def post(self, path: str, json: dict | None = None, timeout: float = 10) -> None:
        """POST *path*, see `request`.

        Every failure surfaces as a `HomeAssistantError` so the UI shows a
        translated message instead of a raw aiohttp exception."""
        try:
            async with self.request(
                "POST", path, json=json, timeout=aiohttp.ClientTimeout(total=timeout)
            ) as response:
                response.raise_for_status()
        except (aiohttp.ClientError, TimeoutError) as err:
            self._fail(path, err)

    def _fail(self, path: str, err: aiohttp.ClientError | TimeoutError) -> NoReturn:
        # The raw error goes to the log only; the user sees a translated text.
        # Never log a ClientResponseError itself: its repr() contains the request
        # headers and with them the token (#445).
        reason = f"HTTP {err.status}" if isinstance(err, aiohttp.ClientResponseError) else repr(err)
        _LOGGER.error("GLP request failed: %s %s", path, reason)
        raise request_error(err) from err

    async def _fetch(self) -> None:
        # The token endpoint needs no credentials.
        try:
            async with self._session.get(
                f"{self._url}/api/token",
                timeout=aiohttp.ClientTimeout(total=5),
            ) as tr:
                if tr.status < 400:
                    td = await tr.json()
                    if isinstance(td, dict) and td.get("apiToken"):
                        self._cached_headers = {"X-GLP-Token": td["apiToken"]}
                else:
                    _LOGGER.warning(
                        "GLP /api/token returned %s — check add-on logs for denied IP",
                        tr.status,
                    )
        except GLP_READ_ERRORS as token_err:
            _LOGGER.warning("GLP token fetch failed: %s", token_err)
