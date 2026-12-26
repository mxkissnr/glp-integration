"""Tests for #109: write-capable control entities (light/number/switch/
button + operation-mode/release-channel select) added on top of the new
GlpSettingsCoordinator (GET /api/machine/settings?category=<c>, 30 s) and
the machine_coordinator's extended GET /api/machine/live merge
(sysState.operationMode/coreVersion/timeAlive).

Follows the same full-hass + aioclient_mock pattern as
test_ready_by_service.py: set up a real config entry through
tests.common.mock_all_coordinator_endpoints, then assert entity state and
(for writes) the exact POST url/body recorded on mock_calls. Runs on
strict_aioclient_mock, so a request this file did not mock fails the test.
`_setup_entry(enable=...)` pre-registers entities that start disabled on new
installs (#341), so the existing-install path sees them enabled.
"""
from typing import Any

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.gaggiuino_profiler.const import DOMAIN
from custom_components.gaggiuino_profiler.select import OPERATION_MODE_OPTIONS
from tests.common import mock_all_coordinator_endpoints

# Mirrors the Gaggiuino REST API's actual (live-verified against
# gaggiuino/gaggiuino.github.io's docs/rest-api/rest-api.md) mixed boolean
# representation: several fields below are the JSON *strings* "true"/"false"
# rather than real JSON booleans -- led.state/disco, boiler.brewDeltaState/
# dreamSteamState, display.lcdDarkMode, scales.*. display.lcdCloseOnBrewOff/
# simpleUI ARE real booleans in the same category, on purpose (see
# test_gaggiuino_bool_coercion.py for the dedicated regression coverage this
# mix is meant to exercise).
LED_SETTINGS = {"state": "true", "color": {"R": 10, "G": 20, "B": 30}, "disco": "false", "tof": {"min": 5, "max": 50}}
BOILER_SETTINGS = {
    "steamSetPoint": 145, "offsetTemp": 1.5, "hpwr": 800,
    "mainDivider": 2, "brewDivider": 2, "startupHeatDelta": 5,
    "brewDeltaState": "true", "dreamSteamState": "false",
}
DISPLAY_SETTINGS = {
    "lcdBrightness": 80, "lcdSleep": 5, "lcdGoHome": 10,
    "lcdDarkMode": "false", "lcdCloseOnBrewOff": True, "simpleUI": False,
}
SCALES_SETTINGS = {"forcePredictive": "true", "hwScalesEnabled": "true", "btScalesEnabled": "false"}
SYSTEM_SETTINGS = {"releaseChannel": 1}


async def _setup_entry(
    hass: HomeAssistant,
    strict_aioclient_mock: AiohttpClientMocker,
    *,
    enable: tuple[str, ...] = (),
    machine_live: dict[str, Any] | None = None,
):
    url = "http://glp.example.com"
    mock_all_coordinator_endpoints(
        strict_aioclient_mock,
        url,
        machine_status={"available": True, "profileName": "Adaptive"},
        machine_live=machine_live or {
            "sensorSnap": None,
            "sysState": {"operationMode": 4, "coreVersion": "1.2.3", "timeAlive": 1000},
        },
        settings={
            "boiler": BOILER_SETTINGS,
            "display": DISPLAY_SETTINGS,
            "led": LED_SETTINGS,
            "scales": SCALES_SETTINGS,
            "system": SYSTEM_SETTINGS,
        },
    )
    entry = MockConfigEntry(domain=DOMAIN, data={"url": url})
    entry.add_to_hass(hass)
    registry = er.async_get(hass)
    for key in enable:
        registry.async_get_or_create(
            "number",
            DOMAIN,
            f"{entry.entry_id}_{key}",
            config_entry=entry,
            suggested_object_id=f"gaggiuino_local_profiler_{key}",
        )
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry, url


def _post_calls(strict_aioclient_mock: AiohttpClientMocker):
    return [c for c in strict_aioclient_mock.mock_calls if c[0].lower() == "post"]


# ── light.py ────────────────────────────────────────────────────────────


async def test_led_light_reads_state_and_color(hass: HomeAssistant, strict_aioclient_mock: AiohttpClientMocker) -> None:
    await _setup_entry(hass, strict_aioclient_mock)
    state = hass.states.get("light.gaggiuino_local_profiler_led")
    assert state is not None
    assert state.state == "on"
    assert state.attributes["rgb_color"] == (10, 20, 30)
    assert state.attributes["effect"] == "None"


async def test_led_light_turn_on_posts_full_category_payload(
    hass: HomeAssistant, strict_aioclient_mock: AiohttpClientMocker
) -> None:
    entry, url = await _setup_entry(hass, strict_aioclient_mock)
    strict_aioclient_mock.post(f"{url}/api/machine/settings/led", json={"success": True})

    await hass.services.async_call(
        "light", "turn_on",
        {"entity_id": "light.gaggiuino_local_profiler_led", "rgb_color": [255, 0, 128]},
        blocking=True,
    )
    await hass.async_block_till_done()

    calls = _post_calls(strict_aioclient_mock)
    assert len(calls) == 1
    _, called_url, body, headers = calls[0]
    assert str(called_url).endswith("/api/machine/settings/led")
    # The write goes through the shared GlpAuth.post() helper, so it carries
    # the cached token (and would retry once on a 401).
    assert headers["X-GLP-Token"] == "test-token"
    # #109 review fix: state/disco round-trip as the string "true"/"false"
    # (matching what LED_SETTINGS returned them as), not a real JSON bool.
    assert body["state"] == "true"
    assert body["color"] == {"R": 255, "G": 0, "B": 128}
    assert body["disco"] == "false"  # unrelated existing field preserved as-is


async def test_led_light_turn_off_preserves_color(
    hass: HomeAssistant, strict_aioclient_mock: AiohttpClientMocker
) -> None:
    entry, url = await _setup_entry(hass, strict_aioclient_mock)
    strict_aioclient_mock.post(f"{url}/api/machine/settings/led", json={"success": True})

    await hass.services.async_call(
        "light", "turn_off", {"entity_id": "light.gaggiuino_local_profiler_led"}, blocking=True
    )
    await hass.async_block_till_done()

    _, _, body, _ = _post_calls(strict_aioclient_mock)[0]
    assert body["state"] == "false"
    assert body["color"] == {"R": 10, "G": 20, "B": 30}


# ── number.py ───────────────────────────────────────────────────────────


async def test_number_reads_flat_and_nested_values(
    hass: HomeAssistant, strict_aioclient_mock: AiohttpClientMocker
) -> None:
    await _setup_entry(hass, strict_aioclient_mock, enable=("led_tof_min",))
    steam = hass.states.get("number.gaggiuino_local_profiler_steam_set_point")
    assert steam is not None and steam.state == "145"
    tof_min = hass.states.get("number.gaggiuino_local_profiler_led_tof_min")
    assert tof_min is not None and tof_min.state == "5"


async def test_number_set_value_merges_into_flat_boiler_field(
    hass: HomeAssistant, strict_aioclient_mock: AiohttpClientMocker
) -> None:
    entry, url = await _setup_entry(hass, strict_aioclient_mock)
    strict_aioclient_mock.post(f"{url}/api/machine/settings/boiler", json={"success": True})

    await hass.services.async_call(
        "number", "set_value",
        {"entity_id": "number.gaggiuino_local_profiler_steam_set_point", "value": 150},
        blocking=True,
    )
    await hass.async_block_till_done()

    _, called_url, body, _ = _post_calls(strict_aioclient_mock)[0]
    assert str(called_url).endswith("/api/machine/settings/boiler")
    assert body["steamSetPoint"] == 150
    assert body["mainDivider"] == 2  # sibling field preserved


@pytest.mark.parametrize(
    ("value", "expected"),
    [(5.5, 5.5), (6, 6)],
)
async def test_number_set_value_keeps_a_half_step(
    hass: HomeAssistant, strict_aioclient_mock: AiohttpClientMocker, value: float, expected: float
) -> None:
    """startupHeatDelta is 5 in the payload, so it reads as an int; 5.5 must not become 5."""
    entry, url = await _setup_entry(hass, strict_aioclient_mock, enable=("startup_heat_delta",))
    strict_aioclient_mock.post(f"{url}/api/machine/settings/boiler", json={"success": True})

    await hass.services.async_call(
        "number", "set_value",
        {"entity_id": "number.gaggiuino_local_profiler_startup_heat_delta", "value": value},
        blocking=True,
    )
    await hass.async_block_till_done()

    _, _, body, _ = _post_calls(strict_aioclient_mock)[0]
    assert body["startupHeatDelta"] == expected
    assert isinstance(body["startupHeatDelta"], type(expected))


async def test_number_set_value_merges_into_nested_led_field(
    hass: HomeAssistant, strict_aioclient_mock: AiohttpClientMocker
) -> None:
    entry, url = await _setup_entry(hass, strict_aioclient_mock, enable=("led_tof_min",))
    strict_aioclient_mock.post(f"{url}/api/machine/settings/led", json={"success": True})

    await hass.services.async_call(
        "number", "set_value",
        {"entity_id": "number.gaggiuino_local_profiler_led_tof_min", "value": 15},
        blocking=True,
    )
    await hass.async_block_till_done()

    _, called_url, body, _ = _post_calls(strict_aioclient_mock)[0]
    assert str(called_url).endswith("/api/machine/settings/led")
    assert body["tof"] == {"min": 15, "max": 50}
    assert body["state"] == "true"  # sibling top-level field preserved as-is


# ── switch.py ───────────────────────────────────────────────────────────


async def test_switch_reads_state(hass: HomeAssistant, strict_aioclient_mock: AiohttpClientMocker) -> None:
    await _setup_entry(hass, strict_aioclient_mock)
    assert hass.states.get("switch.gaggiuino_local_profiler_brew_delta_state").state == "on"
    assert hass.states.get("switch.gaggiuino_local_profiler_dream_steam_state").state == "off"


async def test_switch_turn_on_merges_into_category_payload(
    hass: HomeAssistant, strict_aioclient_mock: AiohttpClientMocker
) -> None:
    entry, url = await _setup_entry(hass, strict_aioclient_mock)
    strict_aioclient_mock.post(f"{url}/api/machine/settings/scales", json={"success": True})

    await hass.services.async_call(
        "switch", "turn_on",
        {"entity_id": "switch.gaggiuino_local_profiler_bt_scales_enabled"},
        blocking=True,
    )
    await hass.async_block_till_done()

    _, called_url, body, _ = _post_calls(strict_aioclient_mock)[0]
    assert str(called_url).endswith("/api/machine/settings/scales")
    # #109 review fix: round-trips as the string "true", matching what
    # SCALES_SETTINGS returned this field as, not a real JSON bool.
    assert body["btScalesEnabled"] == "true"
    assert body["hwScalesEnabled"] == "true"  # sibling field preserved as-is


# ── button.py ───────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("entity_id", "path"),
    [
        ("button.gaggiuino_local_profiler_tare_scale", "/api/machine/tare"),
        ("button.gaggiuino_local_profiler_save_settings", "/api/machine/settings/save"),
        ("button.gaggiuino_local_profiler_save_active_profile", "/api/machine/profile/save"),
    ],
)
async def test_button_posts_to_its_endpoint(
    hass: HomeAssistant, strict_aioclient_mock: AiohttpClientMocker, entity_id: str, path: str
) -> None:
    _, url = await _setup_entry(hass, strict_aioclient_mock)
    strict_aioclient_mock.post(f"{url}{path}", json={"ok": True})

    await hass.services.async_call("button", "press", {"entity_id": entity_id}, blocking=True)
    await hass.async_block_till_done()

    _, called_url, _, _ = _post_calls(strict_aioclient_mock)[0]
    assert str(called_url).endswith(path)


# ── select.py: GlpOperationModeSelect / GlpReleaseChannelSelect ──────────


async def test_operation_mode_select_options_exclude_brew_manual(
    hass: HomeAssistant, strict_aioclient_mock: AiohttpClientMocker
) -> None:
    await _setup_entry(hass, strict_aioclient_mock)
    state = hass.states.get("select.gaggiuino_local_profiler_operation_mode")
    assert state is not None
    assert "BREW_MANUAL" not in state.attributes["options"]
    assert set(state.attributes["options"]) == {
        "BREW_AUTO", "FLUSH", "DESCALE", "STEAM", "FLUSH_AUTO", "HOT_WATER", "HOME",
    }


async def test_operation_mode_select_current_option_from_live_sys_state(
    hass: HomeAssistant, strict_aioclient_mock: AiohttpClientMocker
) -> None:
    await _setup_entry(hass, strict_aioclient_mock)
    # sysState.operationMode == 4 in the mocked /api/machine/live -> STEAM
    state = hass.states.get("select.gaggiuino_local_profiler_operation_mode")
    assert state.state == "STEAM"


async def test_operation_mode_select_posts_mode_and_refreshes(
    hass: HomeAssistant, strict_aioclient_mock: AiohttpClientMocker
) -> None:
    entry, url = await _setup_entry(hass, strict_aioclient_mock)
    strict_aioclient_mock.post(f"{url}/api/machine/opmode", json={"ok": True})

    def _machine_status_gets() -> int:
        return sum(
            1 for call in strict_aioclient_mock.mock_calls
            if call[0].lower() == "get" and str(call[1]).endswith("/api/machine/status")
        )

    gets_before = _machine_status_gets()

    await hass.services.async_call(
        "select", "select_option",
        {"entity_id": "select.gaggiuino_local_profiler_operation_mode", "option": "FLUSH"},
        blocking=True,
    )
    await hass.async_block_till_done()

    _, called_url, body, _ = _post_calls(strict_aioclient_mock)[0]
    assert str(called_url).endswith("/api/machine/opmode")
    assert body == {"mode": "FLUSH"}

    # async_select_option() awaits async_request_refresh() after the POST, so
    # the machine coordinator polls again -- without it the select keeps
    # showing the mode it was switched away from until the next 5 s tick.
    assert _machine_status_gets() == gets_before + 1


GAGGIMATE_MODES = ["BREW_AUTO", "GRIND", "HOT_WATER", "STANDBY", "STEAM"]


@pytest.mark.parametrize(
    ("sys_state", "expected"),
    [({"operationMode": "STANDBY"}, "STANDBY"), ({"operationMode": "GRIND"}, "GRIND"), (None, "unknown")],
    ids=["standby", "grind", "not-connected"],
)
async def test_operation_mode_select_offers_the_modes_of_a_gaggimate(
    hass: HomeAssistant,
    strict_aioclient_mock: AiohttpClientMocker,
    sys_state: dict[str, str] | None,
    expected: str,
) -> None:
    await _setup_entry(
        hass,
        strict_aioclient_mock,
        machine_live={"sensorSnap": None, "sysState": sys_state, "operationModes": GAGGIMATE_MODES},
    )
    state = hass.states.get("select.gaggiuino_local_profiler_operation_mode")
    assert state.state == expected
    assert state.attributes["options"] == GAGGIMATE_MODES


@pytest.mark.parametrize("modes", [None, [], "STANDBY", [1, 2]])
async def test_operation_mode_select_falls_back_without_a_usable_mode_list(
    hass: HomeAssistant, strict_aioclient_mock: AiohttpClientMocker, modes: Any
) -> None:
    await _setup_entry(
        hass,
        strict_aioclient_mock,
        machine_live={"sysState": {"operationMode": 2}, "operationModes": modes},
    )
    state = hass.states.get("select.gaggiuino_local_profiler_operation_mode")
    assert state.state == "FLUSH"
    assert state.attributes["options"] == OPERATION_MODE_OPTIONS


@pytest.mark.parametrize(
    ("status", "key"),
    [(403, "machine_control_disabled"), (409, "machine_not_ready"), (502, "app_request_rejected")],
)
async def test_operation_mode_select_names_the_reason_of_a_refused_switch(
    hass: HomeAssistant, strict_aioclient_mock: AiohttpClientMocker, status: int, key: str
) -> None:
    _, url = await _setup_entry(
        hass,
        strict_aioclient_mock,
        machine_live={"sysState": {"operationMode": "BREW_AUTO"}, "operationModes": GAGGIMATE_MODES},
    )
    strict_aioclient_mock.post(f"{url}/api/machine/opmode", status=status, json={"error": "refused"})

    with pytest.raises(HomeAssistantError) as exc_info:
        await hass.services.async_call(
            "select", "select_option",
            {"entity_id": "select.gaggiuino_local_profiler_operation_mode", "option": "STANDBY"},
            blocking=True,
        )

    assert exc_info.value.translation_key == key


async def test_release_channel_select_reads_and_writes(
    hass: HomeAssistant, strict_aioclient_mock: AiohttpClientMocker
) -> None:
    entry, url = await _setup_entry(hass, strict_aioclient_mock)
    state = hass.states.get("select.gaggiuino_local_profiler_release_channel")
    assert state is not None
    assert state.state == "test"  # releaseChannel: 1 in SYSTEM_SETTINGS

    strict_aioclient_mock.post(f"{url}/api/machine/settings/system", json={"success": True})
    await hass.services.async_call(
        "select", "select_option",
        {"entity_id": "select.gaggiuino_local_profiler_release_channel", "option": "debug"},
        blocking=True,
    )
    await hass.async_block_till_done()

    post_calls = _post_calls(strict_aioclient_mock)
    _, called_url, body, _ = post_calls[-1]
    assert str(called_url).endswith("/api/machine/settings/system")
    assert body["releaseChannel"] == 2
