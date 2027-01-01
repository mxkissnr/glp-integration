"""Tests for the gaggiuino_profiler.set_ready_by service (#59, part 2/3 of
the ready-by preheat timer feature — part 1 is the app's
POST /api/preheat/ready-by endpoint, mxkissnr/gaggiuino-local-profiler#542)
and the two new preheat sensors it feeds: preheat_ready_by_target_at and
preheat_planned_switch_on_at."""
from datetime import UTC, datetime

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import (
    AiohttpClientMocker,
    AiohttpClientMockResponse,
)
from yarl import URL

from custom_components.gaggiuino_profiler.const import DOMAIN
from tests.common import mock_all_coordinator_endpoints

READY_BY_TARGET_AT_MS = 1806566400000  # 2027-03-01T00:00:00Z (epoch-ms)
PLANNED_SWITCH_ON_AT_MS = 1806565500000  # 15 min earlier


async def _setup_entry(
    hass: HomeAssistant, strict_aioclient_mock: AiohttpClientMocker, preheat: dict | None = None
):
    url = "http://glp.example.com"
    mock_all_coordinator_endpoints(strict_aioclient_mock, url, preheat=preheat)
    entry = MockConfigEntry(domain=DOMAIN, data={"url": url})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry, url


def _entity_by_unique_id(hass: HomeAssistant, unique_id: str):
    registry = er.async_get(hass)
    return next((e for e in registry.entities.values() if e.unique_id == unique_id), None)


async def test_set_ready_by_posts_epoch_ms_and_refreshes(
    hass: HomeAssistant, strict_aioclient_mock: AiohttpClientMocker
) -> None:
    entry, url = await _setup_entry(hass, strict_aioclient_mock)
    strict_aioclient_mock.post(
        f"{url}/api/preheat/ready-by",
        json={"ready": False, "readyByTargetAt": READY_BY_TARGET_AT_MS, "plannedSwitchOnAt": PLANNED_SWITCH_ON_AT_MS},
    )

    assert hass.services.has_service(DOMAIN, "set_ready_by")
    target_time = datetime.fromtimestamp(READY_BY_TARGET_AT_MS / 1000, tz=UTC)
    await hass.services.async_call(
        DOMAIN, "set_ready_by", {"target_time": target_time}, blocking=True
    )
    await hass.async_block_till_done()

    post_calls = [c for c in strict_aioclient_mock.mock_calls if c[0].lower() == "post"]
    assert len(post_calls) == 1
    _, called_url, body, _ = post_calls[0]
    assert str(called_url).endswith("/api/preheat/ready-by")
    assert body == {"targetAt": READY_BY_TARGET_AT_MS}


async def test_set_ready_by_without_target_time_clears(
    hass: HomeAssistant, strict_aioclient_mock: AiohttpClientMocker
) -> None:
    entry, url = await _setup_entry(hass, strict_aioclient_mock)
    strict_aioclient_mock.post(
        f"{url}/api/preheat/ready-by",
        json={"ready": False, "readyByTargetAt": None, "plannedSwitchOnAt": None},
    )

    await hass.services.async_call(DOMAIN, "set_ready_by", {}, blocking=True)
    await hass.async_block_till_done()

    post_calls = [c for c in strict_aioclient_mock.mock_calls if c[0].lower() == "post"]
    assert len(post_calls) == 1
    _, _, body, _ = post_calls[0]
    assert body == {"targetAt": None}


async def test_set_ready_by_surfaces_400_as_home_assistant_error(
    hass: HomeAssistant, strict_aioclient_mock: AiohttpClientMocker
) -> None:
    entry, url = await _setup_entry(hass, strict_aioclient_mock)
    strict_aioclient_mock.post(
        f"{url}/api/preheat/ready-by",
        status=400,
        json={"error": "switch_entity not configured"},
    )

    target_time = datetime.fromtimestamp(READY_BY_TARGET_AT_MS / 1000, tz=UTC)
    with pytest.raises(HomeAssistantError, match="switch_entity not configured"):
        await hass.services.async_call(
            DOMAIN, "set_ready_by", {"target_time": target_time}, blocking=True
        )
    await hass.async_block_till_done()


async def test_ready_by_sensors_read_coordinator_data(
    hass: HomeAssistant, strict_aioclient_mock: AiohttpClientMocker
) -> None:
    entry, url = await _setup_entry(
        hass,
        strict_aioclient_mock,
        preheat={
            "ready": False,
            "readyByTargetAt": READY_BY_TARGET_AT_MS,
            "plannedSwitchOnAt": PLANNED_SWITCH_ON_AT_MS,
        },
    )

    target_entry = _entity_by_unique_id(hass, f"{entry.entry_id}_preheat_ready_by_target_at")
    assert target_entry is not None
    target_state = hass.states.get(target_entry.entity_id)
    assert target_state is not None
    assert target_state.state == datetime.fromtimestamp(
        READY_BY_TARGET_AT_MS / 1000, tz=UTC
    ).isoformat()

    switch_on_entry = _entity_by_unique_id(hass, f"{entry.entry_id}_preheat_planned_switch_on_at")
    assert switch_on_entry is not None
    switch_on_state = hass.states.get(switch_on_entry.entity_id)
    assert switch_on_state is not None
    assert switch_on_state.state == datetime.fromtimestamp(
        PLANNED_SWITCH_ON_AT_MS / 1000, tz=UTC
    ).isoformat()


async def test_ready_by_sensors_are_none_when_not_scheduled(
    hass: HomeAssistant, strict_aioclient_mock: AiohttpClientMocker
) -> None:
    entry, url = await _setup_entry(
        hass, strict_aioclient_mock, preheat={"ready": False, "readyByTargetAt": None, "plannedSwitchOnAt": None}
    )

    target_entry = _entity_by_unique_id(hass, f"{entry.entry_id}_preheat_ready_by_target_at")
    target_state = hass.states.get(target_entry.entity_id)
    assert target_state.state == "unknown"


async def test_actions_retry_once_with_a_fresh_token(
    hass: HomeAssistant, strict_aioclient_mock: AiohttpClientMocker
) -> None:
    """After a restore the cached token is stale; the first call must still work."""
    _, url = await _setup_entry(hass, strict_aioclient_mock)
    for path, service, data in (
        ("/api/preheat/ready-by", "set_ready_by", {}),
        ("/api/maintenance/backflush/done", "maintenance_done", {"task": "backflush"}),
    ):
        answers = [401, 200]

        async def answer(
            method: str, called_url: URL, _data: object, answers: list[int] = answers
        ) -> AiohttpClientMockResponse:
            return AiohttpClientMockResponse(method, called_url, status=answers.pop(0), json={})

        strict_aioclient_mock.post(f"{url}{path}", side_effect=answer)
        await hass.services.async_call(DOMAIN, service, data, blocking=True)
        assert answers == []
