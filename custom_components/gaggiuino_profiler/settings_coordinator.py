"""Coordinator that polls the Gaggiuino machine's settings via the GLP
add-on's settings proxy (#597/#109) -- backs the write-capable light/number/
switch/select (release channel) config entities.
"""
from __future__ import annotations

import asyncio
import logging
from datetime import timedelta

import aiohttp
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator

from .auth import GLP_READ_ERRORS, GlpAuth
from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)

SETTINGS_INTERVAL_SECONDS = 30

# Categories consumed by light.py/number.py/switch.py/select.py's
# GlpReleaseChannelSelect (#109) -- "theme" and "versions" aren't used by any
# entity in this round. Fetched individually via ?category= (rather than the
# unfiltered /api/machine/settings) since that's the add-on's documented
# per-category response shape, and it's also the exact payload shape these
# entities POST back on write (full-category read-modify-write).
SETTINGS_CATEGORIES = ("boiler", "display", "led", "scales", "system")


class GlpSettingsCoordinator(DataUpdateCoordinator):
    """Poll GET /api/machine/settings?category=<c> for every category the
    control entities need, one dict per category so a write (e.g. number.py
    changing a single boiler field) can resubmit the full unchanged payload
    rather than clobbering sibling fields.

    Returns an empty dict (not an error) when the settings proxy is
    unavailable (machine off, non-Gaggiuino machine, 501/502 from the
    add-on) so entities show as unavailable rather than triggering HA error
    states -- same convention as GlpMachineCoordinator.

    Multi-machine (#48): default-machine-only for v1, same scope note as
    GlpMachineCoordinator -- see the "Multi-machine" scope note in sensor.py
    and this issue's own text (#109).
    """

    def __init__(
        self,
        hass: HomeAssistant,
        session: aiohttp.ClientSession,
        url: str,
        auth: GlpAuth,
    ) -> None:
        super().__init__(
            hass,
            _LOGGER,
            name=f"{DOMAIN}_settings",
            update_interval=timedelta(seconds=SETTINGS_INTERVAL_SECONDS),
        )
        self._session = session
        self._url = url.rstrip("/")
        # Public (unlike the private `_auth` on the other coordinators) --
        # entities read/write settings directly (light.py/number.py/switch.py/
        # select.py's GlpReleaseChannelSelect), the same `coordinator.auth`
        # access pattern select.py's GlpProfileSelect already uses against
        # GlpDataCoordinator.
        self.auth = auth

    async def _read_category(self, headers: dict, category: str) -> dict:
        """GET one settings category; raises the read error instead of hiding it."""
        async with self._session.get(
            f"{self._url}/api/machine/settings?category={category}",
            headers=headers,
            timeout=aiohttp.ClientTimeout(total=5),
        ) as r:
            r.raise_for_status()
            data = await r.json(content_type=None)
        if not isinstance(data, dict):
            raise ValueError(f"settings category {category} is not a JSON object")
        return data

    async def _fetch_category(self, headers: dict, category: str) -> tuple[str, dict | None]:
        """Poll one category; a failed category is left out of the result."""
        try:
            return category, await self._read_category(headers, category)
        except GLP_READ_ERRORS as err:
            if self.auth.reject_if_unauthorized(err):
                _LOGGER.debug("GLP rejected the API token for settings category %s", category)
            else:
                _LOGGER.debug("GLP machine settings category %s unreachable: %s", category, err)
            return category, None

    async def async_fetch_category(self, category: str) -> dict:
        """Fetch one settings category fresh, for read-modify-write entities.

        Raises a translated HomeAssistantError per failure (app unreachable,
        HTTP error status, invalid body) instead of returning None like the
        poll does, so a write is aborted rather than built from a stale
        snapshot. The raw error stays the cause, never the message (#435).
        """
        headers = await self.auth.headers()
        try:
            return await self._read_category(headers, category)
        except aiohttp.ClientResponseError as err:
            self.auth.reject_if_unauthorized(err)
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="settings_rejected",
                translation_placeholders={"category": category, "status": str(err.status)},
            ) from err
        except (aiohttp.ClientError, TimeoutError) as err:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="settings_unreachable",
                translation_placeholders={"category": category},
            ) from err
        except ValueError as err:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="settings_invalid",
                translation_placeholders={"category": category},
            ) from err

    async def _async_update_data(self) -> dict:
        try:
            headers = await self.auth.headers()
        except GLP_READ_ERRORS as err:
            raise self.auth.update_failed(err, machine=True) from err
        results = await asyncio.gather(
            *(self._fetch_category(headers, category) for category in SETTINGS_CATEGORIES)
        )
        return {category: payload for category, payload in results if payload is not None}
