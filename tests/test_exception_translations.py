"""#341: the errors the integration raises carry translation keys.

Home Assistant's `exception-translations` quality-scale rule wants every
`HomeAssistantError` / `ServiceValidationError` raised with a
`translation_domain`, a `translation_key` that exists under `exceptions` in
`translations/<lang>.json`, and no positional message, so the frontend shows
the text in the user's language.

Since #433 the coordinators' `UpdateFailed` follows the same rule; the scan includes it.

`str(err)` is built lazily from the cached English translations, so it only
yields the filled-in text once an entry of the integration is set up. The
tests below therefore assert on `translation_key` / `translation_placeholders`
and only compare the rendered text where the entry is set up.
"""
import ast
import json
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from unittest import mock

import aiohttp
import pytest
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.gaggiuino_profiler.auth import GlpAuth
from custom_components.gaggiuino_profiler.const import DOMAIN
from custom_components.gaggiuino_profiler.settings_coordinator import GlpSettingsCoordinator
from tests.common import mock_all_coordinator_endpoints

COMPONENT_DIR = Path(__file__).resolve().parent.parent / "custom_components" / "gaggiuino_profiler"
URL = "http://glp.example.com"
READY_BY_TARGET_AT_MS = 1806566400000  # 2027-03-01T00:00:00Z (epoch-ms)

EXCEPTION_CLASSES = {"HomeAssistantError", "ServiceValidationError", "UpdateFailed"}
PLACEHOLDER_RE = re.compile(r"\{([^{}]*)\}")


def _english_exceptions() -> dict:
    return json.loads((COMPONENT_DIR / "translations" / "en.json").read_text())["exceptions"]


def _raise_calls():
    for path in sorted(COMPONENT_DIR.glob("*.py")):
        tree = ast.parse(path.read_text())
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Name)
                and node.func.id in EXCEPTION_CLASSES
            ):
                yield path, node


def test_every_raise_uses_a_translation_key() -> None:
    exceptions = _english_exceptions()
    used: set[str] = set()

    for path, call in _raise_calls():
        where = (path.name, call.lineno)
        # A positional message would win over the translation in the frontend.
        assert not call.args, where
        keywords = {kw.arg: kw.value for kw in call.keywords if kw.arg}
        domain = keywords.get("translation_domain")
        assert isinstance(domain, ast.Name) and domain.id == "DOMAIN", where
        key_node = keywords.get("translation_key")
        assert isinstance(key_node, ast.Constant) and isinstance(key_node.value, str), where
        key = key_node.value
        assert key in exceptions, (path.name, key)
        used.add(key)

        placeholders = keywords.get("translation_placeholders")
        if isinstance(placeholders, ast.Dict):
            names = {
                placeholder.value
                for placeholder in placeholders.keys
                if isinstance(placeholder, ast.Constant)
            }
            assert names == set(PLACEHOLDER_RE.findall(exceptions[key]["message"])), (path.name, key)

    # No dead texts in en.json and no key the code invents.
    assert used == set(exceptions)


async def _setup_entry(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker):
    mock_all_coordinator_endpoints(aioclient_mock, URL)
    entry = MockConfigEntry(domain=DOMAIN, data={"url": URL})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def test_invalid_maintenance_task_raises_a_translated_validation_error(
    hass: HomeAssistant, strict_aioclient_mock: AiohttpClientMocker
) -> None:
    await _setup_entry(hass, strict_aioclient_mock)

    with pytest.raises(ServiceValidationError) as exc_info:
        await hass.services.async_call(
            DOMAIN, "maintenance_done", {"task": "../evil"}, blocking=True
        )

    err = exc_info.value
    assert err.translation_key == "invalid_maintenance_task"
    assert err.translation_placeholders == {"task": "../evil"}


async def test_rejected_ready_by_time_carries_the_reason(
    hass: HomeAssistant, strict_aioclient_mock: AiohttpClientMocker
) -> None:
    await _setup_entry(hass, strict_aioclient_mock)
    strict_aioclient_mock.post(
        f"{URL}/api/preheat/ready-by",
        status=400,
        json={"error": "switch_entity not configured"},
    )

    target_time = datetime.fromtimestamp(READY_BY_TARGET_AT_MS / 1000, tz=UTC)
    with pytest.raises(HomeAssistantError) as exc_info:
        await hass.services.async_call(
            DOMAIN, "set_ready_by", {"target_time": target_time}, blocking=True
        )

    err = exc_info.value
    assert err.translation_key == "ready_by_rejected"
    assert err.translation_placeholders == {"reason": "switch_entity not configured"}
    # The entry is set up, so the English text is available and filled in.
    assert str(err) == "The GLP app rejected the ready-by time: switch_entity not configured"


async def test_rejected_ready_by_time_without_a_reason_uses_the_generic_text(
    hass: HomeAssistant, strict_aioclient_mock: AiohttpClientMocker
) -> None:
    await _setup_entry(hass, strict_aioclient_mock)
    strict_aioclient_mock.post(f"{URL}/api/preheat/ready-by", status=400, json={})

    target_time = datetime.fromtimestamp(READY_BY_TARGET_AT_MS / 1000, tz=UTC)
    with pytest.raises(HomeAssistantError) as exc_info:
        await hass.services.async_call(
            DOMAIN, "set_ready_by", {"target_time": target_time}, blocking=True
        )

    assert exc_info.value.translation_key == "ready_by_rejected_no_reason"


def _make_coordinator(hass: HomeAssistant) -> GlpSettingsCoordinator:
    session = async_get_clientsession(hass)
    return GlpSettingsCoordinator(hass, session, URL, GlpAuth(session, URL))


@pytest.mark.parametrize(
    "response",
    [{"status": 502}, {"exc": aiohttp.ClientConnectionError("boom")}, {"text": "not json"}],
    ids=["rejected", "unreachable", "invalid"],
)
async def test_unavailable_settings_category_raises_a_translated_error(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, response: dict[str, Any]
) -> None:
    """The former catch-all `settings_unavailable` key is gone (#435): every
    failure of a settings read raises one of the three specific keys."""
    aioclient_mock.get(f"{URL}/api/token", json={"apiToken": "tok-123"})
    aioclient_mock.get(f"{URL}/api/machine/settings?category=boiler", **response)

    with pytest.raises(HomeAssistantError) as exc_info:
        await _make_coordinator(hass).async_fetch_category("boiler")

    assert exc_info.value.translation_key in {
        "settings_rejected",
        "settings_unreachable",
        "settings_invalid",
    }
    assert "settings_unavailable" not in _english_exceptions()


async def test_rejected_settings_category_raises_a_translated_error(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    aioclient_mock.get(f"{URL}/api/token", json={"apiToken": "tok-123"})
    aioclient_mock.get(f"{URL}/api/machine/settings?category=boiler", status=502)

    with pytest.raises(HomeAssistantError) as exc_info:
        await _make_coordinator(hass).async_fetch_category("boiler")

    err = exc_info.value
    assert err.translation_key == "settings_rejected"
    assert err.translation_placeholders == {"category": "boiler", "status": "502"}


@pytest.mark.parametrize(
    "error",
    [aiohttp.ClientConnectionError("boom"), TimeoutError()],
    ids=["connection-error", "timeout"],
)
async def test_unreachable_settings_category_raises_a_translated_error(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, error: Exception
) -> None:
    aioclient_mock.get(f"{URL}/api/token", json={"apiToken": "tok-123"})
    aioclient_mock.get(f"{URL}/api/machine/settings?category=boiler", exc=error)

    with pytest.raises(HomeAssistantError) as exc_info:
        await _make_coordinator(hass).async_fetch_category("boiler")

    err = exc_info.value
    assert err.translation_key == "settings_unreachable"
    assert err.translation_placeholders == {"category": "boiler"}
    assert err.__cause__ is error


@pytest.mark.parametrize(
    "response",
    [{"text": "not json"}, {"json": ["boiler"]}],
    ids=["not-json", "not-an-object"],
)
async def test_invalid_settings_category_raises_a_translated_error(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, response: dict[str, Any]
) -> None:
    aioclient_mock.get(f"{URL}/api/token", json={"apiToken": "tok-123"})
    aioclient_mock.get(f"{URL}/api/machine/settings?category=boiler", **response)

    with pytest.raises(HomeAssistantError) as exc_info:
        await _make_coordinator(hass).async_fetch_category("boiler")

    err = exc_info.value
    assert err.translation_key == "settings_invalid"
    assert err.translation_placeholders == {"category": "boiler"}


async def test_settings_category_401_drops_the_cached_token(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    aioclient_mock.get(f"{URL}/api/token", json={"apiToken": "tok-123"})
    aioclient_mock.get(f"{URL}/api/machine/settings?category=boiler", status=401)
    coordinator = _make_coordinator(hass)

    with pytest.raises(HomeAssistantError) as exc_info:
        await coordinator.async_fetch_category("boiler")

    err = exc_info.value
    assert err.translation_key == "settings_rejected"
    assert err.translation_placeholders == {"category": "boiler", "status": "401"}

    # The cached token was dropped, so the next read fetches a new one.
    await coordinator.auth.headers()
    token_calls = [
        call for call in aioclient_mock.mock_calls if str(call[1]).endswith("/api/token")
    ]
    assert len(token_calls) == 2


# (action, data, HTTP method, path) of the three domain-wide actions (#433).
ACTION_REQUESTS = (
    ("maintenance_done", {"task": "descaling"}, "post", "/api/maintenance/descaling/done"),
    ("backup", {}, "get", "/api/backup"),
    ("set_ready_by", {}, "post", "/api/preheat/ready-by"),
)


@pytest.mark.parametrize(("service", "data"), [(service, data) for service, data, _, _ in ACTION_REQUESTS])
async def test_actions_raise_a_translated_error_without_a_loaded_entry(
    hass: HomeAssistant,
    strict_aioclient_mock: AiohttpClientMocker,
    service: str,
    data: dict[str, Any],
) -> None:
    entry = await _setup_entry(hass, strict_aioclient_mock)
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()

    with pytest.raises(ServiceValidationError) as exc_info:
        await hass.services.async_call(DOMAIN, service, data, blocking=True)

    assert exc_info.value.translation_key == "no_loaded_entry"


@pytest.mark.parametrize(("service", "data", "method", "path"), ACTION_REQUESTS)
async def test_actions_raise_app_unreachable_when_the_app_cannot_be_reached(
    hass: HomeAssistant,
    strict_aioclient_mock: AiohttpClientMocker,
    service: str,
    data: dict[str, Any],
    method: str,
    path: str,
) -> None:
    await _setup_entry(hass, strict_aioclient_mock)
    getattr(strict_aioclient_mock, method)(
        f"{URL}{path}", exc=aiohttp.ClientConnectionError("connection refused")
    )

    with pytest.raises(HomeAssistantError) as exc_info:
        await hass.services.async_call(DOMAIN, service, data, blocking=True)

    err = exc_info.value
    assert err.translation_key == "app_unreachable"
    assert not err.translation_placeholders
    assert isinstance(err.__cause__, aiohttp.ClientConnectionError)
    assert "connection refused" not in str(err)


@pytest.mark.parametrize(("service", "data", "method", "path"), ACTION_REQUESTS)
async def test_actions_raise_app_request_rejected_with_the_http_status(
    hass: HomeAssistant,
    strict_aioclient_mock: AiohttpClientMocker,
    service: str,
    data: dict[str, Any],
    method: str,
    path: str,
) -> None:
    await _setup_entry(hass, strict_aioclient_mock)
    getattr(strict_aioclient_mock, method)(f"{URL}{path}", status=500)

    with pytest.raises(HomeAssistantError) as exc_info:
        await hass.services.async_call(DOMAIN, service, data, blocking=True)

    err = exc_info.value
    assert err.translation_key == "app_request_rejected"
    assert err.translation_placeholders == {"status": "500"}
    # The entry is set up, so the English text is available and filled in.
    # Home Assistant strips the trailing period of a translated exception message.
    assert str(err) == "The GLP app rejected the request (HTTP status 500)"


async def test_backup_raises_backup_write_failed_when_the_folder_cannot_be_written(
    hass: HomeAssistant, strict_aioclient_mock: AiohttpClientMocker, tmp_path: Path
) -> None:
    await _setup_entry(hass, strict_aioclient_mock)
    strict_aioclient_mock.get(f"{URL}/api/backup", json={"glp_backup": True, "shots": []})
    # A plain file where the backup folder should be: creating the folder fails.
    blocker = tmp_path / "glp_backups"
    blocker.write_text("not a folder")
    real_path = hass.config.path
    events = []
    hass.bus.async_listen(f"{DOMAIN}_backup_created", lambda e: events.append(e))

    with (
        mock.patch.object(
            hass.config,
            "path",
            side_effect=lambda *parts: str(blocker) if parts == ("glp_backups",) else real_path(*parts),
        ),
        pytest.raises(HomeAssistantError) as exc_info,
    ):
        await hass.services.async_call(DOMAIN, "backup", {}, blocking=True)
    await hass.async_block_till_done()

    assert exc_info.value.translation_key == "backup_write_failed"
    assert events == []


async def test_backup_raises_backup_invalid_for_a_body_that_is_not_a_backup(
    hass: HomeAssistant, strict_aioclient_mock: AiohttpClientMocker
) -> None:
    await _setup_entry(hass, strict_aioclient_mock)
    strict_aioclient_mock.get(f"{URL}/api/backup", text="not json")
    events = []
    hass.bus.async_listen(f"{DOMAIN}_backup_created", lambda e: events.append(e))

    with pytest.raises(HomeAssistantError) as exc_info:
        await hass.services.async_call(DOMAIN, "backup", {}, blocking=True)
    await hass.async_block_till_done()

    assert exc_info.value.translation_key == "backup_invalid"
    assert events == []
