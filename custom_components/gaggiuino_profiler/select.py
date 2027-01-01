"""Profile selector for the Gaggiuino machine — replaces ALERTua/hass-gaggiuino."""
from __future__ import annotations

from typing import TYPE_CHECKING

import aiohttp
from homeassistant.components.select import SelectEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory, Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .coordinator import GlpDataCoordinator
from .entity import GlpEntity
from .machine_coordinator import GlpMachineCoordinator
from .settings_coordinator import GlpSettingsCoordinator

if TYPE_CHECKING:
    from . import GlpConfigEntry

# Every entity in this platform talks to the app, so serialize its updates.
PARALLEL_UPDATES = 1

# #109: OperationModeDto enum, transcribed from
# gaggiuino-local-profiler's lib/gaggiuino-proto.js -- the add-on's
# GET /api/machine/live returns sysState.operationMode as this numeric wire
# value (protobuf-ts binary decode, not the JSON enum name), so the select
# needs its own reverse mapping to resolve a display option from it.
# BREW_MANUAL (1) is deliberately excluded from OPERATION_MODE_OPTIONS --
# the add-on's own /api/machine/opmode rejects it with a 400 (live-verified
# no-op while idle).
_OPERATION_MODE_BY_INDEX: dict[int, str] = {
    0: "BREW_AUTO",
    1: "BREW_MANUAL",
    2: "FLUSH",
    3: "DESCALE",
    4: "STEAM",
    5: "FLUSH_AUTO",
    6: "HOT_WATER",
    7: "HOME",
}
OPERATION_MODE_OPTIONS: list[str] = [
    v for v in _OPERATION_MODE_BY_INDEX.values() if v != "BREW_MANUAL"
]

# #109: releaseChannel (category `system`) is a plain 0/1/2 integer, not a
# WS-protobuf enum -- see gaggiuino-local-profiler's settings proxy docs.
_RELEASE_CHANNEL_BY_INDEX: dict[int, str] = {0: "stable", 1: "test", 2: "debug"}
_RELEASE_CHANNEL_BY_NAME: dict[str, int] = {v: k for k, v in _RELEASE_CHANNEL_BY_INDEX.items()}
RELEASE_CHANNEL_OPTIONS: list[str] = list(_RELEASE_CHANNEL_BY_NAME)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: GlpConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    coordinator: GlpDataCoordinator            = entry.runtime_data.data
    machine_coordinator: GlpMachineCoordinator = entry.runtime_data.machine
    settings_coordinator: GlpSettingsCoordinator = entry.runtime_data.settings
    async_add_entities([
        GlpProfileSelect(coordinator, machine_coordinator, entry),
        GlpOperationModeSelect(machine_coordinator, entry),
        GlpReleaseChannelSelect(settings_coordinator, entry),
    ])


class GlpProfileSelect(GlpEntity[GlpDataCoordinator], SelectEntity):
    """Gaggiuino brew profile selector.

    Profile options list comes from the main coordinator (60 s) — profiles
    rarely change. The current selection is read from the machine coordinator
    (5 s) so profile switches on the machine itself are reflected quickly.
    Writing a new profile calls /api/machine/profile/set on the add-on.
    """

    _attr_translation_key = "profile"

    def __init__(
        self,
        coordinator: GlpDataCoordinator,
        machine_coordinator: GlpMachineCoordinator,
        entry: ConfigEntry,
    ) -> None:
        _url = (entry.options.get("url") or entry.data["url"]).rstrip("/")
        super().__init__(coordinator, entry, "profile", url=_url)
        self._machine_coordinator = machine_coordinator
        self.pin_entity_id(Platform.SELECT.value)

    @property
    def suggested_object_id(self) -> str | None:
        return "profile"

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        # CoordinatorEntity only pushes a state update when the coordinator it
        # was constructed with (the 60 s data coordinator) refreshes. This
        # entity's current_option below reads live data from the machine
        # coordinator (5 s) instead, so without this extra subscription a
        # profile switch made directly on the machine's own screen is fetched
        # correctly but never actually reaches Home Assistant/the card until
        # the next slow-coordinator cycle — the same reasoning GlpMachineSensor
        # (sensor.py) already subscribes to the machine coordinator for.
        self.async_on_remove(
            self._machine_coordinator.async_add_listener(self.async_write_ha_state)
        )

    @property
    def options(self) -> list[str]:
        # Full profile list from main coordinator (60 s — rarely changes)
        return self.coordinator.data.get("profile_options") or []

    @property
    def current_option(self) -> str | None:
        # Live profile name from machine coordinator (5 s)
        if self._machine_coordinator.data:
            return self._machine_coordinator.data.get("profileName")
        return self.coordinator.data.get("current_profile")

    @property
    def available(self) -> bool:
        if not super().available:
            return False
        return bool(self.options)

    async def async_select_option(self, option: str) -> None:
        await self.coordinator.auth.post("/api/machine/profile/set", json={"option": option})
        # Trigger immediate refresh so the UI reflects the new selection
        await self._machine_coordinator.async_request_refresh()


class GlpOperationModeSelect(GlpEntity[GlpMachineCoordinator], SelectEntity):
    """Machine operation mode. A GaggiMate names its modes itself (#462); without
    that list the Gaggiuino modes apply (BREW_MANUAL deliberately excluded, see
    the constants above). Everyday-use control, not entity_category CONFIG."""

    _attr_translation_key = "operation_mode"

    def __init__(self, coordinator: GlpMachineCoordinator, entry: ConfigEntry) -> None:
        _url = (entry.options.get("url") or entry.data["url"]).rstrip("/")
        super().__init__(coordinator, entry, "operation_mode", url=_url)
        self.pin_entity_id(Platform.SELECT.value)

    @property
    def suggested_object_id(self) -> str | None:
        return "operation_mode"

    @property
    def options(self) -> list[str]:
        return (self.coordinator.data or {}).get("operationModes") or OPERATION_MODE_OPTIONS

    @property
    def available(self) -> bool:
        if not super().available:
            return False
        return bool(self.coordinator.data)

    @property
    def current_option(self) -> str | None:
        if not self.coordinator.data:
            return None
        raw = self.coordinator.data.get("operationMode")
        name = _OPERATION_MODE_BY_INDEX.get(raw) if isinstance(raw, int) else raw
        # BREW_MANUAL (or an unrecognized value) isn't a selectable option --
        # reported as unknown rather than a value SelectEntity can't offer.
        return name if name in self.options else None

    async def async_select_option(self, option: str) -> None:
        try:
            await self.coordinator.auth.post("/api/machine/opmode", json={"mode": option})
        except HomeAssistantError as err:
            status = err.__cause__.status if isinstance(err.__cause__, aiohttp.ClientResponseError) else None
            if status == 403:
                raise HomeAssistantError(
                    translation_domain=DOMAIN, translation_key="machine_control_disabled"
                ) from err
            if status == 409:
                raise HomeAssistantError(translation_domain=DOMAIN, translation_key="machine_not_ready") from err
            raise
        await self.coordinator.async_request_refresh()


class GlpReleaseChannelSelect(GlpEntity[GlpSettingsCoordinator], SelectEntity):
    """Firmware release channel -- category `system`, field `releaseChannel`
    (0/1/2, mapped to stable/test/debug). Settings-backed, entity_category
    CONFIG like number.py/switch.py's settings entries."""

    _attr_translation_key = "release_channel"
    _attr_options = RELEASE_CHANNEL_OPTIONS
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, coordinator: GlpSettingsCoordinator, entry: ConfigEntry) -> None:
        _url = (entry.options.get("url") or entry.data["url"]).rstrip("/")
        super().__init__(coordinator, entry, "release_channel", url=_url)
        self.pin_entity_id(Platform.SELECT.value)

    @property
    def suggested_object_id(self) -> str | None:
        return "release_channel"

    def _settings(self) -> dict:
        return (self.coordinator.data or {}).get("system") or {}

    @property
    def available(self) -> bool:
        if not super().available:
            return False
        return bool(self._settings())

    @property
    def current_option(self) -> str | None:
        raw = self._settings().get("releaseChannel")
        return _RELEASE_CHANNEL_BY_INDEX.get(raw)

    async def async_select_option(self, option: str) -> None:
        payload = dict(await self.coordinator.async_fetch_category("system"))
        payload["releaseChannel"] = _RELEASE_CHANNEL_BY_NAME[option]
        await self.coordinator.auth.post("/api/machine/settings/system", json=payload)
        await self.coordinator.async_request_refresh()
