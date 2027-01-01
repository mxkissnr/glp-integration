"""Tests for GlpDataCoordinator._async_update_data()'s core aggregation
logic (#69) -- previously only exercised incidentally by other test files
that happen to trigger the same code path, with no test asserting on the
aggregation itself: recent-shot downsampling, ratio/yield computation, and
graceful defaulting when a secondary endpoint (maintenance/preheat/
profiles/menu/version) fails while /api/status and /shots.json succeed.
"""
from datetime import UTC, datetime
from typing import Any

import aiohttp
import pytest
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.gaggiuino_profiler.const import DOMAIN
from custom_components.gaggiuino_profiler.coordinator import GlpDataCoordinator, _ds, _parse_ts
from tests.common import mock_all_coordinator_endpoints

URL = "http://glp.example.com"


async def _refresh(hass: HomeAssistant, **kwargs) -> dict:
    session = async_get_clientsession(hass)
    coordinator = GlpDataCoordinator(hass, session, URL)
    return await coordinator._async_update_data()


def _shot(
    shot_id: int = 1,
    dose: int | None = None,
    weight: list[int] | None = None,
    pressure: list[int] | None = None,
    timestamp: int | None = None,
    bean_id: str | None = None,
    **extra,
) -> dict:
    ann = {}
    if dose is not None:
        ann["dose"] = dose
    if bean_id is not None:
        ann["beanId"] = bean_id
    dp = {}
    if weight is not None:
        dp["shotWeight"] = weight
    if pressure is not None:
        dp["pressure"] = pressure
    shot = {"id": shot_id, "annotation": ann, "datapoints": dp}
    if timestamp is not None:
        shot["timestamp"] = timestamp
    shot.update(extra)
    return shot


async def test_ratio_and_yield_computed_from_last_shot(
    hass: HomeAssistant, strict_aioclient_mock: AiohttpClientMocker
) -> None:
    mock_all_coordinator_endpoints(strict_aioclient_mock, URL, shots=[_shot(dose=18, weight=[360])])
    data = await _refresh(hass)
    assert data["last_shot_weight"] == 36.0
    assert data["last_shot_dose"] == 18.0
    assert data["last_shot_ratio"] == 2.0


async def test_no_ratio_without_dose(hass: HomeAssistant, strict_aioclient_mock: AiohttpClientMocker) -> None:
    mock_all_coordinator_endpoints(strict_aioclient_mock, URL, shots=[_shot(weight=[360])])
    data = await _refresh(hass)
    assert data["last_shot_weight"] == 36.0
    assert data["last_shot_dose"] is None
    assert data["last_shot_ratio"] is None


async def test_avg_pressure_computed_from_datapoints(
    hass: HomeAssistant, strict_aioclient_mock: AiohttpClientMocker
) -> None:
    mock_all_coordinator_endpoints(strict_aioclient_mock, URL, shots=[_shot(pressure=[80, 90, 100])])
    data = await _refresh(hass)
    assert data["last_shot_pressure"] == 9.0  # avg(80,90,100)/10 = 9.0


async def test_avg_pressure_uses_the_apps_figure(
    hass: HomeAssistant, strict_aioclient_mock: AiohttpClientMocker
) -> None:
    shot = _shot(pressure=[20, 85, 85, 10], avgPressureBar=8.5)
    mock_all_coordinator_endpoints(strict_aioclient_mock, URL, shots=[shot])
    data = await _refresh(hass)
    assert data["last_shot_pressure"] == 8.5
    assert data["recent_shots"][0]["pressure"] == 8.5


async def test_score_is_coerced_to_a_number(hass: HomeAssistant, strict_aioclient_mock: AiohttpClientMocker) -> None:
    mock_all_coordinator_endpoints(strict_aioclient_mock, URL, shots=[_shot(score=83.6)])
    data = await _refresh(hass)
    assert data["recent_shots"][0]["score"] == 83


async def test_non_numeric_score_is_dropped_rather_than_passed_on(
    hass: HomeAssistant, strict_aioclient_mock: AiohttpClientMocker
) -> None:
    """#195: the attribute must never carry an unvalidated upstream value, and a
    bad one must not take down the whole refresh either."""
    mock_all_coordinator_endpoints(strict_aioclient_mock, URL, shots=[_shot(score="<img src=x onerror=alert(1)>")])
    data = await _refresh(hass)
    assert data["recent_shots"][0]["score"] is None


async def test_missing_score_stays_none(hass: HomeAssistant, strict_aioclient_mock: AiohttpClientMocker) -> None:
    mock_all_coordinator_endpoints(strict_aioclient_mock, URL, shots=[_shot()])
    data = await _refresh(hass)
    assert data["recent_shots"][0]["score"] is None


async def test_empty_shots_list_yields_no_last_shot_fields(
    hass: HomeAssistant, strict_aioclient_mock: AiohttpClientMocker
) -> None:
    mock_all_coordinator_endpoints(strict_aioclient_mock, URL, shots=[])
    data = await _refresh(hass)
    assert data["last_shot_id"] is None
    assert data["last_shot_weight"] is None
    assert data["last_shot_ratio"] is None
    assert data["recent_shots"] == []


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (1_700_000_000, datetime(2023, 11, 14, 22, 13, 20, tzinfo=UTC)),
        (1_700_000_000_000, datetime(2023, 11, 14, 22, 13, 20, tzinfo=UTC)),
        ("2026-12-08T10:00:00Z", datetime(2026, 12, 8, 10, 0, tzinfo=UTC)),
        ("2026-12-08T10:00:00", datetime(2026, 12, 8, 10, 0, tzinfo=UTC)),
    ],
)
def test_parse_ts_reads_seconds_milliseconds_and_iso(value: object, expected: datetime) -> None:
    assert _parse_ts(value) == expected


@pytest.mark.parametrize(
    "value",
    [None, "not a date", "", float("nan"), float("inf"), -1e20, 1e20, {"a": 1}],
)
def test_parse_ts_returns_none_for_unreadable_values(value: object) -> None:
    assert _parse_ts(value) is None


@pytest.mark.parametrize(
    "response",
    [{"text": "not json"}, {"exc": TimeoutError()}, {"exc": aiohttp.ClientConnectionError()}],
    ids=["invalid", "timeout", "unreachable"],
)
async def test_optional_endpoint_read_error_defaults_gracefully(
    hass: HomeAssistant, strict_aioclient_mock: AiohttpClientMocker, response: dict[str, Any]
) -> None:
    mock_all_coordinator_endpoints(strict_aioclient_mock, URL, shots=[_shot()], skip=("maintenance",))
    # maintenance is skipped above, so its failing body must be registered here.
    strict_aioclient_mock.get(f"{URL}/api/maintenance", **response)
    data = await _refresh(hass)
    assert data["maint_descaling"] == {}
    assert data["grinder_maintenance_status"] is None


async def test_maintenance_endpoint_failure_defaults_gracefully(
    hass: HomeAssistant, strict_aioclient_mock: AiohttpClientMocker
) -> None:
    mock_all_coordinator_endpoints(strict_aioclient_mock, URL, shots=[_shot()], statuses={"maintenance": 500})
    data = await _refresh(hass)
    assert data["maint_descaling"] == {}
    assert data["grinder_maintenance_status"] is None
    assert data["grinder_maintenance_details"] == {}


async def test_menu_endpoint_failure_defaults_to_empty_drink_lookup(
    hass: HomeAssistant, strict_aioclient_mock: AiohttpClientMocker
) -> None:
    mock_all_coordinator_endpoints(
        strict_aioclient_mock,
        URL,
        shots=[_shot(drinkType="latte")],
        statuses={"menu": 500},
    )
    data = await _refresh(hass)
    assert data["recent_shots"][0]["drink_type"] is None


async def test_version_endpoint_failure_defaults_gracefully(
    hass: HomeAssistant, strict_aioclient_mock: AiohttpClientMocker
) -> None:
    mock_all_coordinator_endpoints(strict_aioclient_mock, URL, shots=[_shot()], statuses={"version": 500})
    data = await _refresh(hass)
    assert data["version_current"] is None
    assert data["version_latest"] is None
    assert data["version_update_available"] is False


async def test_grinder_maintenance_status_is_the_worst_across_grinders(
    hass: HomeAssistant, strict_aioclient_mock: AiohttpClientMocker
) -> None:
    mock_all_coordinator_endpoints(
        strict_aioclient_mock,
        URL,
        shots=[_shot()],
        maintenance={
            "grinder_1": {"status": "ok", "grinderName": "Niche"},
            "grinder_2": {"status": "due", "grinderName": "DF64"},
            "grinder_3": {"status": "soon", "grinderName": "K6"},
        },
    )
    data = await _refresh(hass)
    assert data["grinder_maintenance_status"] == "due"
    assert set(data["grinder_maintenance_details"]) == {"Niche", "DF64", "K6"}


async def _maint_refresh(hass: HomeAssistant, strict_aioclient_mock: AiohttpClientMocker, maintenance: dict) -> dict:
    mock_all_coordinator_endpoints(
        strict_aioclient_mock, URL, shots=[_shot()], maintenance=maintenance
    )
    return await _refresh(hass)


async def test_paused_grinder_is_left_out_of_the_worst_status(
    hass: HomeAssistant, strict_aioclient_mock: AiohttpClientMocker
) -> None:
    data = await _maint_refresh(hass, strict_aioclient_mock, {
        "grinder_1": {"status": "ok", "grinderName": "Niche"},
        "grinder_2": {"status": "paused", "grinderName": "DF64", "pausedAt": 1763000000000},
    })
    assert data["grinder_maintenance_status"] == "ok"
    assert data["grinder_maintenance_details"]["DF64"]["status"] == "paused"


async def test_disabled_grinder_is_left_out_even_when_due(
    hass: HomeAssistant, strict_aioclient_mock: AiohttpClientMocker
) -> None:
    data = await _maint_refresh(hass, strict_aioclient_mock, {
        "grinder_1": {"status": "soon", "grinderName": "Niche"},
        "grinder_2": {"status": "due", "disabled": True, "grinderName": "DF64"},
    })
    assert data["grinder_maintenance_status"] == "soon"
    assert data["grinder_maintenance_details"]["DF64"]["status"] == "disabled"


async def test_only_paused_grinders_report_paused(
    hass: HomeAssistant, strict_aioclient_mock: AiohttpClientMocker
) -> None:
    data = await _maint_refresh(hass, strict_aioclient_mock, {
        "grinder_1": {"status": "paused", "grinderName": "Niche"},
        "grinder_2": {"status": "paused", "grinderName": "DF64"},
        "grinder_3": {"status": "due", "disabled": True, "grinderName": "K6"},
    })
    assert data["grinder_maintenance_status"] == "paused"


async def test_only_disabled_grinders_report_none(
    hass: HomeAssistant, strict_aioclient_mock: AiohttpClientMocker
) -> None:
    data = await _maint_refresh(hass, strict_aioclient_mock, {
        "grinder_1": {"status": "due", "disabled": True, "grinderName": "Niche"},
        "grinder_2": {"status": "ok", "disabled": True, "grinderName": "DF64"},
    })
    assert data["grinder_maintenance_status"] is None


async def test_unknown_grinder_status_is_ignored_and_passed_through(
    hass: HomeAssistant, strict_aioclient_mock: AiohttpClientMocker
) -> None:
    data = await _maint_refresh(hass, strict_aioclient_mock, {
        "grinder_1": {"status": "ok", "grinderName": "Niche"},
        "grinder_2": {"status": "something_new", "grinderName": "DF64"},
    })
    assert data["grinder_maintenance_status"] == "ok"
    assert data["grinder_maintenance_details"]["DF64"]["status"] == "something_new"


async def test_fixed_maintenance_sensors_carry_paused_and_disabled(
    hass: HomeAssistant, strict_aioclient_mock: AiohttpClientMocker
) -> None:
    data = await _maint_refresh(hass, strict_aioclient_mock, {
        "descaling": {"status": "paused", "pausedAt": 1763000000000, "daysSince": 4},
        "backflush": {"status": "due", "disabled": True},
        "grouphead": {"status": "due", "disabled": False},
    })
    assert data["maint_descaling"]["status"] == "paused"
    assert data["maint_descaling"]["daysSince"] == 4
    assert data["maint_backflush"]["status"] == "disabled"
    assert data["maint_grouphead"]["status"] == "due"


async def test_older_payload_without_paused_or_disabled_is_unchanged(
    hass: HomeAssistant, strict_aioclient_mock: AiohttpClientMocker
) -> None:
    data = await _maint_refresh(hass, strict_aioclient_mock, {
        "descaling": {"status": "soon", "daysSince": 20},
        "grinder_1": {"status": "ok", "grinderName": "Niche"},
    })
    assert data["maint_descaling"]["status"] == "soon"
    assert data["maint_descaling"]["daysSince"] == 20
    assert data["grinder_maintenance_status"] == "ok"


async def test_recent_shots_curves_are_downsampled_to_40_points(
    hass: HomeAssistant, strict_aioclient_mock: AiohttpClientMocker
) -> None:
    long_pressure = list(range(100))
    mock_all_coordinator_endpoints(strict_aioclient_mock, URL, shots=[_shot(pressure=long_pressure)])
    data = await _refresh(hass)
    dp = data["recent_shots"][0]["dp"]
    assert len(dp["p"]) <= 40
    assert dp["p"][-1] == long_pressure[-1]  # _ds always keeps the last point


def test_ds_keeps_short_arrays_unchanged() -> None:
    short = [1, 2, 3]
    assert _ds(short) == short


def test_ds_downsamples_and_keeps_last_point() -> None:
    long_arr = list(range(200))
    result = _ds(long_arr, n=40)
    assert len(result) == 40
    assert result[-1] == 199
    assert result[0] == 0


async def test_recent_shots_threads_bean_id_from_annotation(
    hass: HomeAssistant, strict_aioclient_mock: AiohttpClientMocker
) -> None:
    mock_all_coordinator_endpoints(strict_aioclient_mock, URL, shots=[_shot(bean_id="bean-42")])
    data = await _refresh(hass)
    assert data["recent_shots"][0]["beanId"] == "bean-42"


async def test_recent_shots_bean_id_is_none_without_annotation_field(
    hass: HomeAssistant, strict_aioclient_mock: AiohttpClientMocker
) -> None:
    mock_all_coordinator_endpoints(strict_aioclient_mock, URL, shots=[_shot()])
    data = await _refresh(hass)
    assert data["recent_shots"][0]["beanId"] is None


async def test_shot_completed_event_fires_on_new_last_shot(
    hass: HomeAssistant, strict_aioclient_mock: AiohttpClientMocker
) -> None:
    events: list[dict] = []
    hass.bus.async_listen(f"{DOMAIN}_shot_completed", lambda event: events.append(event.data))

    url = URL
    mock_all_coordinator_endpoints(strict_aioclient_mock, URL, shots=[_shot(shot_id=1, dose=18, weight=[360])])
    entry = MockConfigEntry(domain=DOMAIN, data={"url": url})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert events == []  # first refresh never fires -- no prior shot to compare against

    strict_aioclient_mock.clear_requests()
    mock_all_coordinator_endpoints(
        strict_aioclient_mock, URL, shots=[_shot(shot_id=1), _shot(shot_id=2, dose=18, weight=[360])]
    )
    coordinator = entry.runtime_data.data
    await coordinator.async_refresh()
    await hass.async_block_till_done()

    assert len(events) == 1
    assert events[0]["shot_id"] == 2
    assert events[0]["dose_g"] == 18.0
    assert events[0]["yield_g"] == 36.0
    assert events[0]["ratio"] == 2.0
