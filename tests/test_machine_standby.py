"""Tests for #219: a GaggiMate in standby (`GET /api/preheat` reports
`standby: true`) is exposed as a `Machine Standby` binary sensor, and while it
is in standby the preheat elapsed/remaining sensors report `unknown` instead
of the app's frozen full/zero countdown. Older app versions (and Gaggiuino)
omit the key entirely, which must read as not-standby with the counters passed
through unchanged.

Scope note: these tests use the `hass` and `strict_aioclient_mock` fixtures
defined in `tests/conftest.py` and mock the coordinator endpoints through
`tests.common.mock_all_coordinator_endpoints`.

The bundled `www/glp-card.js` is deliberately left untouched — the card's
standby display is tracked in glp-lovelace-card#195 and the bundle is synced at
release.
"""
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.gaggiuino_profiler.const import DOMAIN
from custom_components.gaggiuino_profiler.coordinator import GlpDataCoordinator
from tests.common import load_icons, mock_all_coordinator_endpoints

URL = "http://glp.example.com"

MACHINES_ONE = [
    {
        "id": 1,
        "name": "Gaggiuino",
        "type": "gaggiuino",
        "isDefault": True,
        "enabled": True,
        "reachable": True,
        "on": True,
    },
]


async def _refresh(hass: HomeAssistant, strict_aioclient_mock: AiohttpClientMocker, *, preheat: dict) -> dict:
    mock_all_coordinator_endpoints(strict_aioclient_mock, URL, status={"machines": MACHINES_ONE}, preheat=preheat)
    session = async_get_clientsession(hass)
    coordinator = GlpDataCoordinator(hass, session, URL)
    return await coordinator._async_update_data()


async def _setup_entry(hass: HomeAssistant, strict_aioclient_mock: AiohttpClientMocker, *, preheat: dict):
    mock_all_coordinator_endpoints(strict_aioclient_mock, URL, status={"machines": MACHINES_ONE}, preheat=preheat)
    entry = MockConfigEntry(domain=DOMAIN, data={"url": URL})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


def _state(hass: HomeAssistant, entry: MockConfigEntry, key: str):
    registry = er.async_get(hass)
    entity_id = next(
        (e.entity_id for e in registry.entities.values() if e.unique_id == f"{entry.entry_id}_{key}"),
        None,
    )
    assert entity_id is not None, f"no entity registered for key={key}"
    return hass.states.get(entity_id)


# --- coordinator aggregation -------------------------------------------------

async def test_standby_true_sets_machine_standby_and_hides_preheat_counters(
    hass: HomeAssistant, strict_aioclient_mock: AiohttpClientMocker
) -> None:
    data = await _refresh(
        hass, strict_aioclient_mock,
        preheat={"ready": False, "elapsed": 0, "remaining": 300, "standby": True},
    )
    assert data["machine_standby"] is True
    assert data["preheat_elapsed"] is None
    assert data["preheat_remaining"] is None


async def test_standby_false_passes_preheat_counters_through(
    hass: HomeAssistant, strict_aioclient_mock: AiohttpClientMocker
) -> None:
    data = await _refresh(
        hass, strict_aioclient_mock,
        preheat={"ready": False, "elapsed": 12, "remaining": 288, "standby": False},
    )
    assert data["machine_standby"] is False
    assert data["preheat_elapsed"] == 12
    assert data["preheat_remaining"] == 288


async def test_missing_standby_key_defaults_to_false(
    hass: HomeAssistant, strict_aioclient_mock: AiohttpClientMocker
) -> None:
    """Older app versions don't send `standby` at all."""
    data = await _refresh(
        hass, strict_aioclient_mock,
        preheat={"ready": False, "elapsed": 12, "remaining": 288},
    )
    assert data["machine_standby"] is False
    assert data["preheat_elapsed"] == 12
    assert data["preheat_remaining"] == 288


# --- entities ----------------------------------------------------------------

async def test_standby_true_sensor_is_on_and_counters_unknown(
    hass: HomeAssistant, strict_aioclient_mock: AiohttpClientMocker
) -> None:
    entry = await _setup_entry(
        hass, strict_aioclient_mock,
        preheat={"ready": False, "elapsed": 0, "remaining": 300, "standby": True},
    )
    standby = _state(hass, entry, "machine_standby")
    assert standby.state == "on"
    # #339: the icon lives in icons.json now, so the frontend resolves it from
    # the entity's translation key instead of the state attribute.
    assert load_icons()["entity"]["binary_sensor"]["machine_standby"]["default"] == "mdi:power-sleep"
    assert "device_class" not in standby.attributes
    assert _state(hass, entry, "preheat_elapsed").state == "unknown"
    assert _state(hass, entry, "preheat_remaining").state == "unknown"


async def test_standby_false_sensor_is_off_and_counters_pass_through(
    hass: HomeAssistant, strict_aioclient_mock: AiohttpClientMocker
) -> None:
    entry = await _setup_entry(
        hass, strict_aioclient_mock,
        preheat={"ready": False, "elapsed": 12, "remaining": 288, "standby": False},
    )
    assert _state(hass, entry, "machine_standby").state == "off"
    assert _state(hass, entry, "preheat_elapsed").state == "12"
    assert _state(hass, entry, "preheat_remaining").state == "288"


async def test_missing_standby_key_sensor_is_off_and_counters_pass_through(
    hass: HomeAssistant, strict_aioclient_mock: AiohttpClientMocker
) -> None:
    entry = await _setup_entry(hass, strict_aioclient_mock, preheat={"ready": False, "elapsed": 12, "remaining": 288})
    assert _state(hass, entry, "machine_standby").state == "off"
    assert _state(hass, entry, "preheat_elapsed").state == "12"
    assert _state(hass, entry, "preheat_remaining").state == "288"
