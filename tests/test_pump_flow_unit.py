"""Pump flow was registered as L/min up to v1.37.0 although the app sends mL/s (#454)."""
import pytest
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.gaggiuino_profiler.const import DOMAIN
from tests.common import mock_all_coordinator_endpoints

URL = "http://glp.example.com"


@pytest.mark.parametrize(
    ("options", "expected"),
    [
        ({}, "mL/s"),
        ({"sensor.private": {"suggested_unit_of_measurement": "L/min"}}, "mL/s"),
        ({"sensor": {"unit_of_measurement": "L/min"}}, "L/min"),
    ],
    ids=["update from v1.37.0", "old unit already kept by HA", "unit picked by the user"],
)
async def test_existing_pump_flow_sensor_gets_the_right_unit(
    hass: HomeAssistant, strict_aioclient_mock: AiohttpClientMocker, options: dict, expected: str
) -> None:
    entry = MockConfigEntry(domain=DOMAIN, data={"url": URL})
    entry.add_to_hass(hass)
    registry = er.async_get(hass)
    old = registry.async_get_or_create(
        "sensor", DOMAIN, f"{entry.entry_id}_pump_flow", config_entry=entry,
        original_device_class="volume_flow_rate", unit_of_measurement="L/min",
    )
    for domain, values in options.items():
        registry.async_update_entity_options(old.entity_id, domain, values)

    mock_all_coordinator_endpoints(strict_aioclient_mock, URL)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    updated = registry.async_get(old.entity_id)
    assert updated is not None
    assert updated.unit_of_measurement == expected
