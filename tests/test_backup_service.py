"""Tests for the gaggiuino_profiler.backup service (#46) — exports a full
GLP backup via the add-on's existing GET /api/backup endpoint and writes it
to <config>/glp_backups/, firing gaggiuino_profiler_backup_created so
automations (e.g. mobile notify, pre-update backups) can react."""
import json
import os

import pytest
from homeassistant.core import Context, HomeAssistant
from homeassistant.exceptions import Unauthorized
from pytest_homeassistant_custom_component.common import MockConfigEntry, MockUser
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.gaggiuino_profiler.const import DOMAIN
from tests.common import mock_all_coordinator_endpoints

BACKUP_PAYLOAD = {
    "glp_backup": True,
    "version": "1.99.0",
    "created": "2026-07-12T00:00:00Z",
    "shots": [{"id": 1}, {"id": 2}],
    "annotations": {},
    "coffee_library": [],
    "blocklist": [],
    "trash": [],
}


async def _setup_entry(hass: HomeAssistant, strict_aioclient_mock: AiohttpClientMocker):
    url = "http://glp.example.com"
    mock_all_coordinator_endpoints(strict_aioclient_mock, url)
    entry = MockConfigEntry(domain=DOMAIN, data={"url": url})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry, url


async def test_backup_writes_file_and_fires_event(
    hass: HomeAssistant, strict_aioclient_mock: AiohttpClientMocker
) -> None:
    entry, url = await _setup_entry(hass, strict_aioclient_mock)
    strict_aioclient_mock.get(f"{url}/api/backup", json=BACKUP_PAYLOAD)

    events = []
    hass.bus.async_listen(f"{DOMAIN}_backup_created", lambda e: events.append(e))

    assert hass.services.has_service(DOMAIN, "backup")
    await hass.services.async_call(DOMAIN, "backup", {}, blocking=True)
    await hass.async_block_till_done()

    assert len(events) == 1
    path = events[0].data["path"]
    assert events[0].data["shots"] == 2
    assert os.path.isfile(path)
    with open(path, encoding="utf-8") as f:
        written = json.load(f)
    assert written == BACKUP_PAYLOAD

    backup_dir = hass.config.path("glp_backups")
    assert os.path.dirname(path) == backup_dir


async def test_backup_failure_does_not_fire_event(
    hass: HomeAssistant, strict_aioclient_mock: AiohttpClientMocker
) -> None:
    entry, url = await _setup_entry(hass, strict_aioclient_mock)
    strict_aioclient_mock.get(f"{url}/api/backup", status=500)

    events = []
    hass.bus.async_listen(f"{DOMAIN}_backup_created", lambda e: events.append(e))

    # Blind except is intentional: HA core wraps the underlying aiohttp error in
    # whatever exception type its service-call machinery uses for the installed
    # HA version (HomeAssistantError/ServiceValidationError have differed across
    # versions) -- asserting a specific type here would be an HA-version-coupled
    # test change, not a lint fix.
    with pytest.raises(Exception):  # noqa: B017
        await hass.services.async_call(DOMAIN, "backup", {}, blocking=True)
    await hass.async_block_till_done()

    assert events == []


async def test_backup_streams_large_body_to_file(
    hass: HomeAssistant, strict_aioclient_mock: AiohttpClientMocker
) -> None:
    entry, url = await _setup_entry(hass, strict_aioclient_mock)
    large_payload = {
        "glp_backup": True,
        "shots": [{"id": i, "blob": "x" * 20000} for i in range(300)],
    }
    body = json.dumps(large_payload)
    assert len(body) > 5 * 1024 * 1024
    strict_aioclient_mock.get(f"{url}/api/backup", text=body)

    events = []
    hass.bus.async_listen(f"{DOMAIN}_backup_created", lambda e: events.append(e))

    await hass.services.async_call(DOMAIN, "backup", {}, blocking=True)
    await hass.async_block_till_done()

    assert len(events) == 1
    path = events[0].data["path"]
    assert events[0].data["shots"] == 300
    with open(path, encoding="utf-8") as f:
        assert f.read() == body


async def test_backup_rejects_a_non_admin_user(
    hass: HomeAssistant, strict_aioclient_mock: AiohttpClientMocker, hass_read_only_user: MockUser
) -> None:
    """#433: the action writes a full GLP export into the HA config folder, so it is admin only."""
    await _setup_entry(hass, strict_aioclient_mock)
    events = []
    hass.bus.async_listen(f"{DOMAIN}_backup_created", lambda e: events.append(e))

    with pytest.raises(Unauthorized):
        await hass.services.async_call(
            DOMAIN, "backup", {}, blocking=True, context=Context(user_id=hass_read_only_user.id)
        )
    await hass.async_block_till_done()

    assert events == []


async def test_backup_runs_for_an_admin_user(
    hass: HomeAssistant, strict_aioclient_mock: AiohttpClientMocker, hass_admin_user: MockUser
) -> None:
    entry, url = await _setup_entry(hass, strict_aioclient_mock)
    strict_aioclient_mock.get(f"{url}/api/backup", json=BACKUP_PAYLOAD)
    events = []
    hass.bus.async_listen(f"{DOMAIN}_backup_created", lambda e: events.append(e))

    await hass.services.async_call(
        DOMAIN, "backup", {}, blocking=True, context=Context(user_id=hass_admin_user.id)
    )
    await hass.async_block_till_done()

    assert len(events) == 1
