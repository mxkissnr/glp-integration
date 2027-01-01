"""The display name is "Golden Layer Project" (gaggiuino-local-profiler#2603),
but entity ids keep the `gaggiuino_local_profiler_` prefix on a fresh install:
cards, automations and docs rely on it, and existing installs have it."""
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.gaggiuino_profiler.const import DOMAIN
from tests.common import mock_all_coordinator_endpoints

URL = "http://glp.example.com"
PREFIX = "gaggiuino_local_profiler_"
MACHINES = [
    {
        "id": 1, "name": "Gaggiuino", "type": "gaggiuino", "isDefault": True,
        "enabled": True, "reachable": True, "on": True,
    },
]


async def _setup(hass: HomeAssistant, mocker: AiohttpClientMocker, entry: MockConfigEntry) -> None:
    mock_all_coordinator_endpoints(mocker, URL, status={"machines": MACHINES})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


async def test_fresh_install_shows_new_name_and_keeps_entity_ids(
    hass: HomeAssistant, strict_aioclient_mock: AiohttpClientMocker
) -> None:
    entry = MockConfigEntry(domain=DOMAIN, data={"url": URL})
    await _setup(hass, strict_aioclient_mock, entry)

    devices = dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)
    main = [d for d in devices if (DOMAIN, entry.entry_id) in d.identifiers]
    assert [d.name for d in main] == ["Golden Layer Project"]

    entities = er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)
    platforms = {e.domain for e in entities}
    assert platforms >= {
        "binary_sensor", "button", "event", "image", "light", "number", "select", "sensor", "switch", "update",
    }
    wrong = [e.entity_id for e in entities if not e.entity_id.split(".")[1].startswith(PREFIX)]
    assert wrong == []


async def test_update_keeps_registered_entity_id_and_renames_device(
    hass: HomeAssistant, strict_aioclient_mock: AiohttpClientMocker
) -> None:
    entry = MockConfigEntry(domain=DOMAIN, data={"url": URL})
    entry.add_to_hass(hass)
    old = dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id,
        identifiers={(DOMAIN, entry.entry_id)},
        name="Gaggiuino Local Profiler",
    )
    er.async_get(hass).async_get_or_create(
        "binary_sensor", DOMAIN, f"{entry.entry_id}_is_brewing",
        suggested_object_id="my_own_brewing_id", config_entry=entry, device_id=old.id,
    )
    mock_all_coordinator_endpoints(strict_aioclient_mock, URL, status={"machines": MACHINES})
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    device = dr.async_get(hass).async_get(old.id)
    assert device is not None
    assert device.name == "Golden Layer Project"
    assert er.async_get(hass).async_get_entity_id(
        "binary_sensor", DOMAIN, f"{entry.entry_id}_is_brewing"
    ) == "binary_sensor.my_own_brewing_id"
