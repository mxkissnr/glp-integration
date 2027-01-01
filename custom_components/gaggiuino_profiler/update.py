from __future__ import annotations

from typing import TYPE_CHECKING

from homeassistant.components.update import UpdateEntity, UpdateEntityFeature
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .coordinator import GlpDataCoordinator
from .entity import GlpEntity

if TYPE_CHECKING:
    from . import GlpConfigEntry

# Installing firmware calls the app, so serialize the platform's updates.
PARALLEL_UPDATES = 1


async def async_setup_entry(
    hass: HomeAssistant,
    entry: GlpConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    coordinator: GlpDataCoordinator = entry.runtime_data.data
    async_add_entities([GlpUpdateEntity(coordinator, entry), GlpMachineFirmwareUpdate(coordinator, entry)])


class GlpUpdateEntity(GlpEntity[GlpDataCoordinator], UpdateEntity):
    """Read-only version display — no install capability.

    HA already creates its own Supervisor-backed update entity for the
    add-on (update.<slug>_glp_update), which goes through the Supervisor's
    own update path. Triggering an install from here required the add-on
    to hold the Supervisor "manager" role (see mxkissnr/gaggiuino-local-
    profiler#514, #515, #516) just to duplicate that — dropped in favor of
    relying on HA's native entity (this repo's #54). This entity stays for
    non-Supervisor installs (plain Docker), where it's the only update
    signal available and self-install was never possible anyway (GLP's
    /api/update always returned 503 there).
    """

    _attr_translation_key = "update"
    _attr_title = "Golden Layer Project"

    def __init__(self, coordinator: GlpDataCoordinator, entry: GlpConfigEntry) -> None:
        super().__init__(coordinator, entry, "update")
        self.pin_entity_id(Platform.UPDATE.value)

    @property
    def suggested_object_id(self) -> str | None:
        return "update"

    @property
    def installed_version(self) -> str | None:
        if self.coordinator.data is None:
            return None
        return self.coordinator.data.get("version_current")

    @property
    def latest_version(self) -> str | None:
        if self.coordinator.data is None:
            return None
        return self.coordinator.data.get("version_latest")

    @property
    def release_url(self) -> str | None:
        if self.coordinator.data is None:
            return None
        return self.coordinator.data.get("version_release_url")


class GlpMachineFirmwareUpdate(GlpEntity[GlpDataCoordinator], UpdateEntity):
    """Update availability + install trigger for the espresso machine's own
    firmware (#125, Phase 2 of gaggiuino-local-profiler#620).

    Unlike GlpUpdateEntity above (the app's own self-update, deliberately
    install-less -- see that class's docstring), installing here is a plain
    HTTP proxy to the physical machine's existing OTA endpoint
    (POST /api/machine/firmware/update -> the Gaggiuino's own
    /api/firmware/update-all), with no Supervisor-role entanglement, so it's
    safe to support.

    Deliberately does NOT declare UpdateEntityFeature.PROGRESS: the
    machine's own /api/firmware/progress response shape has never been
    exercised by any GLP frontend code (checked at the time this was
    written -- zero usages), so its real field names are unverified. Firing
    off the OTA and letting `installed_version` catch up on Home
    Assistant's own next coordinator poll (once the machine reports its new
    coreVersion) is the version-supported without asserting an unconfirmed
    payload shape.

    On a non-Gaggiuino machine (e.g. GaggiMate, no settingsProxy support)
    the add-on's endpoint returns 501; the coordinator fetch already treats
    that as "no data" (see coordinator.py), so `installed_version` and
    `latest_version` stay None and Home Assistant shows the entity as
    "Unknown". It stays available because the data coordinator's own
    refresh still succeeds.
    """

    _attr_translation_key = "firmware_update"
    _attr_title = "Machine Firmware"
    _attr_supported_features = UpdateEntityFeature.INSTALL

    def __init__(self, coordinator: GlpDataCoordinator, entry: GlpConfigEntry) -> None:
        _url = (entry.options.get("url") or entry.data["url"]).rstrip("/")
        super().__init__(coordinator, entry, "firmware_update", url=_url)
        self.pin_entity_id(Platform.UPDATE.value)

    @property
    def suggested_object_id(self) -> str | None:
        return "machine_firmware"

    @property
    def installed_version(self) -> str | None:
        if self.coordinator.data is None:
            return None
        return self.coordinator.data.get("firmware_installed")

    @property
    def latest_version(self) -> str | None:
        if self.coordinator.data is None:
            return None
        latest = self.coordinator.data.get("firmware_latest")
        if latest:
            return latest
        # #191: the add-on couldn't resolve the latest Gaggiuino release
        # (machine unreachable, GitHub rate-limited/unreachable). Fall back to
        # the installed coreVersion so HA shows the current version / "up to
        # date" instead of "Unknown". Trade-off: a genuinely pending update is
        # hidden until the add-on's `latest` lookup recovers -- but
        # `firmware_update_available` (surfaced separately) stays false
        # meanwhile, and the entity flips to "update available" on its own once
        # a real latest arrives.
        return self.coordinator.data.get("firmware_installed")

    @property
    def release_url(self) -> str | None:
        if self.coordinator.data is None:
            return None
        return self.coordinator.data.get("firmware_release_url")

    @property
    def has_update(self) -> bool:
        # Gaggiuino/GaggiMate release tags are not reliably comparable as
        # versions, so Home Assistant 2026.11+'s explicit availability hook
        # (#325) reports the app's own `updateAvailable` flag instead.
        data = self.coordinator.data
        if data is not None and "firmware_update_available" in data:
            return bool(data["firmware_update_available"])
        base = getattr(super(), "has_update", None)
        if base is not None:
            return bool(base)
        # Older cores have no UpdateEntity.has_update and never read this;
        # fall back to the plain version comparison HA would have done.
        installed, latest = self.installed_version, self.latest_version
        return installed is not None and latest is not None and latest != installed

    async def async_install(self, version: str | None, backup: bool, **kwargs: object) -> None:
        await self.coordinator.auth.post("/api/machine/firmware/update", json={})
        await self.coordinator.async_request_refresh()
