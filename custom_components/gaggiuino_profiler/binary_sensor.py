from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
    BinarySensorEntityDescription,
)
from homeassistant.const import EntityCategory, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .coordinator import GlpDataCoordinator
from .entity import GlpAdditionalMachineEntity, GlpEntity
from .live_coordinator import GlpLiveCoordinator
from .machine_coordinator import GlpMachineCoordinator

if TYPE_CHECKING:
    from . import GlpConfigEntry

# Read-only platform: entities only mirror the coordinators.
PARALLEL_UPDATES = 0


@dataclass(frozen=True)
class GlpMachineBinarySensorDescription(BinarySensorEntityDescription):
    data_key: str = ""
    # Only set on the two fault sensors (#108) -- exposed as the
    # `fault_reason` extra state attribute.
    reason_key: str = ""


# #108: relay/valve states and sensor-fault flags merged into
# /api/machine/status by gaggiuino-local-profiler#597/#599.
MACHINE_BINARY_SENSORS: tuple[GlpMachineBinarySensorDescription, ...] = (
    GlpMachineBinarySensorDescription(
        key="thermocouple_faulted",
        translation_key="thermocouple_faulted",
        data_key="thermocoupleFaulted",
        reason_key="thermocoupleFaultReason",
        device_class=BinarySensorDeviceClass.PROBLEM,
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    GlpMachineBinarySensorDescription(
        key="pressure_sensor_faulted",
        translation_key="pressure_sensor_faulted",
        data_key="pressureSensorFaulted",
        reason_key="pressureSensorFaultReason",
        device_class=BinarySensorDeviceClass.PROBLEM,
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    GlpMachineBinarySensorDescription(
        key="boiler_state",
        translation_key="boiler_state",
        data_key="boilerState",
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    GlpMachineBinarySensorDescription(
        key="valve_state",
        translation_key="valve_state",
        data_key="valveState",
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    GlpMachineBinarySensorDescription(
        key="steam_valve_state",
        translation_key="steam_valve_state",
        data_key="steamValveState",
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    GlpMachineBinarySensorDescription(
        key="valve_b_state",
        translation_key="valve_b_state",
        data_key="valveBState",
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    GlpMachineBinarySensorDescription(
        key="steam_boiler_relay_state",
        translation_key="steam_boiler_relay_state",
        data_key="steamBoilerRelayState",
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: GlpConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    live_coordinator: GlpLiveCoordinator       = entry.runtime_data.live
    data_coordinator: GlpDataCoordinator       = entry.runtime_data.data
    machine_coordinator: GlpMachineCoordinator = entry.runtime_data.machine
    parent_device_id: str | None               = entry.runtime_data.parent_device_id
    async_add_entities([
        IsBrewingSensor(live_coordinator, entry),
        PreheatReadySensor(data_coordinator, entry, parent_device_id),
        MachineStandbySensor(data_coordinator, entry),
        SteamSwitchSensor(machine_coordinator, entry),
        *[GlpMachineBinarySensor(machine_coordinator, entry, d) for d in MACHINE_BINARY_SENSORS],
    ])

    # Multi-machine (#48) — one "Reachable" binary_sensor per additional
    # machine, same dynamic-add-on-coordinator-update pattern and same
    # scope note as GlpAdditionalMachineSensor in sensor.py: reachable/on
    # are the only fields genuinely available per machine from the app's
    # machines[] registry array today.
    known_machine_ids: set[int] = set()

    def _sync_additional_machines() -> None:
        machines = data_coordinator.data.get("machines") or [] if data_coordinator.data else []
        new_entities = []
        for m in machines:
            mid = m.get("id")
            if mid is None or m.get("isDefault") or mid in known_machine_ids:
                continue
            known_machine_ids.add(mid)
            new_entities.append(
                GlpAdditionalMachineReachableSensor(
                    data_coordinator, entry, mid, m.get("name") or f"Machine {mid}", parent_device_id
                )
            )
        if new_entities:
            async_add_entities(new_entities)

    _sync_additional_machines()
    entry.async_on_unload(data_coordinator.async_add_listener(_sync_additional_machines))


class IsBrewingSensor(GlpEntity[GlpLiveCoordinator], BinarySensorEntity):
    _attr_translation_key = "is_brewing"
    _attr_device_class = BinarySensorDeviceClass.RUNNING
    # Live sample data changes every 2 s; keep it out of the recorder (the
    # bundled cards still read it live from the state machine).
    _unrecorded_attributes = frozenset({"datapoints", "seq"})

    def __init__(self, coordinator: GlpLiveCoordinator, entry: GlpConfigEntry) -> None:
        super().__init__(coordinator, entry, "is_brewing")
        self.pin_entity_id(Platform.BINARY_SENSOR.value)

    @property
    def suggested_object_id(self) -> str | None:
        return "brewing"

    @property
    def is_on(self) -> bool | None:
        if self.coordinator.data is None:
            return None
        return bool(self.coordinator.data.get("isLive"))

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        data = self.coordinator.data
        if not data:
            return {}
        # #186: isFlushing/isDescaling are separate live-session flags on the
        # same live-snapshot payload, independent of an active brew -- always
        # exposed (unlike profile_name/seq/datapoints below) so the card can
        # render a flush/descale indicator even when isLive is false.
        attrs: dict[str, Any] = {
            "is_flushing":  bool(data.get("isFlushing")),
            "is_descaling": bool(data.get("isDescaling")),
        }
        dp = data.get("datapoints")
        if dp:
            attrs.update({
                "profile_name": data.get("profileName"),
                "seq":          data.get("seq"),
                "datapoints":   dp,
            })
        return attrs


class PreheatReadySensor(GlpEntity[GlpDataCoordinator], BinarySensorEntity):
    _attr_translation_key = "preheat_ready"

    def __init__(
        self,
        coordinator: GlpDataCoordinator,
        entry: GlpConfigEntry,
        parent_device_id: str | None = None,
    ) -> None:
        super().__init__(coordinator, entry, "preheat_ready", group="preheat", parent_device_id=parent_device_id)
        self.pin_entity_id(Platform.BINARY_SENSOR.value)

    @property
    def suggested_object_id(self) -> str | None:
        return "preheat_ready"

    @property
    def is_on(self) -> bool | None:
        if self.coordinator.data is None:
            return None
        return bool(self.coordinator.data.get("preheat_ready"))


class MachineStandbySensor(GlpEntity[GlpDataCoordinator], BinarySensorEntity):
    """#219: true while a GaggiMate reports standby; Gaggiuino always reports false."""

    _attr_translation_key = "machine_standby"

    def __init__(self, coordinator: GlpDataCoordinator, entry: GlpConfigEntry) -> None:
        super().__init__(coordinator, entry, "machine_standby")
        self.pin_entity_id(Platform.BINARY_SENSOR.value)

    @property
    def suggested_object_id(self) -> str | None:
        return "machine_standby"

    @property
    def is_on(self) -> bool | None:
        if self.coordinator.data is None:
            return None
        return bool(self.coordinator.data.get("machine_standby"))


class SteamSwitchSensor(GlpEntity[GlpMachineCoordinator], BinarySensorEntity):
    """Physical steam switch state from the Gaggiuino machine."""

    _attr_translation_key = "steam_switch"
    _attr_device_class = BinarySensorDeviceClass.HEAT

    def __init__(self, coordinator: GlpMachineCoordinator, entry: GlpConfigEntry) -> None:
        super().__init__(coordinator, entry, "steam_switch")
        self.pin_entity_id(Platform.BINARY_SENSOR.value)

    @property
    def suggested_object_id(self) -> str | None:
        return "steam_switch"

    @property
    def available(self) -> bool:
        if not super().available:
            return False
        return bool(self.coordinator.data)

    @property
    def is_on(self) -> bool | None:
        if not self.coordinator.data:
            return None
        return bool(self.coordinator.data.get("steamSwitchState"))


class GlpMachineBinarySensor(GlpEntity[GlpMachineCoordinator], BinarySensorEntity):
    """Relay/valve state or sensor-fault flag from the Gaggiuino machine (#108)."""

    def __init__(
        self,
        coordinator: GlpMachineCoordinator,
        entry: GlpConfigEntry,
        description: GlpMachineBinarySensorDescription,
    ) -> None:
        super().__init__(coordinator, entry, description.key)
        self.entity_description = description
        self.pin_entity_id(Platform.BINARY_SENSOR.value)

    @property
    def suggested_object_id(self) -> str | None:
        return self.entity_description.key

    @property
    def available(self) -> bool:
        if not super().available:
            return False
        return bool(self.coordinator.data)

    @property
    def is_on(self) -> bool | None:
        if not self.coordinator.data:
            return None
        return bool(self.coordinator.data.get(self.entity_description.data_key))

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        reason_key = self.entity_description.reason_key
        if not reason_key or not self.coordinator.data:
            return {}
        reason = self.coordinator.data.get(reason_key)
        return {"fault_reason": reason} if reason else {}


class GlpAdditionalMachineReachableSensor(GlpAdditionalMachineEntity[GlpDataCoordinator], BinarySensorEntity):
    """Reachability of one additional (non-default) machine (#48)."""

    _attr_translation_key = "reachable"
    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY

    def __init__(
        self,
        coordinator: GlpDataCoordinator,
        entry: GlpConfigEntry,
        machine_id: int,
        machine_name: str,
        parent_device_id: str | None = None,
    ) -> None:
        super().__init__(coordinator, entry, machine_id, machine_name, "reachable", parent_device_id)

    @property
    def suggested_object_id(self) -> str | None:
        # One entity per additional machine: include the machine id so two
        # machines cannot suggest the same object id (see #62/#63).
        return f"machine_{self._machine_id}_reachable"

    def _machine(self) -> dict | None:
        machines = (self.coordinator.data or {}).get("machines") or []
        return next((m for m in machines if m.get("id") == self._machine_id), None)

    @property
    def available(self) -> bool:
        if not super().available:
            return False
        return self._machine() is not None

    @property
    def is_on(self) -> bool | None:
        m = self._machine()
        if not m:
            return None
        return bool(m.get("reachable"))
