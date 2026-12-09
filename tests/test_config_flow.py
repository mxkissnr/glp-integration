"""Tests for config_flow.py's URL/host validation logic."""

import json
from datetime import timedelta
from pathlib import Path

import aiohttp
import pytest
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.gaggiuino_profiler.const import DOMAIN, SCAN_INTERVAL_SECONDS
from tests.common import mock_all_coordinator_endpoints


async def test_invalid_scheme_rejected(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker) -> None:
    """A URL without an http(s) scheme is rejected before any network call."""
    aioclient_mock.get("http://localhost:8099/api/status", status=500)
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": "user"}, data=None
    )
    assert result["type"] == "form"

    result2 = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"url": "ftp://example.com"}
    )
    assert result2["type"] == "form"
    assert result2["errors"] == {"url": "invalid_url"}


async def test_missing_scheme_rejected(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker) -> None:
    aioclient_mock.get("http://localhost:8099/api/status", status=500)
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": "user"}, data=None
    )
    result2 = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"url": "not-a-url"}
    )
    assert result2["type"] == "form"
    assert result2["errors"] == {"url": "invalid_url"}


async def test_valid_url_but_unreachable_reports_cannot_connect(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """A well-formed URL that doesn't respond is a cannot_connect error, not
    silently accepted."""
    aioclient_mock.get("http://localhost:8099/api/status", status=500)
    aioclient_mock.get("http://glp.example.com/api/status", status=500)

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": "user"}, data=None
    )
    result2 = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"url": "http://glp.example.com"}
    )
    assert result2["type"] == "form"
    assert result2["errors"] == {"url": "cannot_connect"}


@pytest.mark.parametrize(
    "error",
    [aiohttp.ClientConnectionError(), TimeoutError(), ValueError("bad url")],
)
async def test_manual_url_read_error_reports_cannot_connect(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, error: Exception
) -> None:
    """Every failure a user-typed URL's probe can raise is a cannot_connect error."""
    aioclient_mock.get("http://localhost:8099/api/status", status=500)
    aioclient_mock.get("http://glp.example.com/api/status", exc=error)

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": "user"}, data=None
    )
    result2 = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"url": "http://glp.example.com"}
    )
    assert result2["type"] == "form"
    assert result2["errors"] == {"url": "cannot_connect"}


async def test_valid_reachable_url_creates_entry(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    aioclient_mock.get("http://localhost:8099/api/status", status=500)
    aioclient_mock.get("http://glp.example.com/api/status", json={"ok": True})
    # Creating the entry runs its setup, which polls every coordinator.
    mock_all_coordinator_endpoints(aioclient_mock, "http://glp.example.com")

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": "user"}, data=None
    )
    result2 = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"url": "http://glp.example.com"}
    )
    assert result2["type"] == "create_entry"
    assert result2["data"]["url"] == "http://glp.example.com"


async def test_trailing_slash_is_stripped(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    aioclient_mock.get("http://localhost:8099/api/status", status=500)
    aioclient_mock.get("http://glp.example.com/api/status", json={"ok": True})
    mock_all_coordinator_endpoints(aioclient_mock, "http://glp.example.com")

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": "user"}, data=None
    )
    result2 = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"url": "http://glp.example.com/"}
    )
    assert result2["type"] == "create_entry"
    assert result2["data"]["url"] == "http://glp.example.com"


async def test_auto_discovery_already_configured_aborts(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """An already configured auto-discovered URL aborts instead of showing the
    manual form (regression: AbortFlow was swallowed by the probe's except)."""
    url = "http://localhost:8099"
    MockConfigEntry(domain=DOMAIN, data={"url": url}, unique_id=url).add_to_hass(hass)
    aioclient_mock.get(f"{url}/api/status", json={"ok": True})

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": "user"}, data=None
    )

    assert result["type"] == "abort"
    assert result["reason"] == "already_configured"


async def test_options_flow_rejects_unreachable_new_url(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, mock_config_entry: MockConfigEntry
) -> None:
    entry = mock_config_entry
    entry.add_to_hass(hass)
    aioclient_mock.get("http://new.example.com/api/status", status=500)

    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] == "form"

    result2 = await hass.config_entries.options.async_configure(
        result["flow_id"], {"url": "http://new.example.com"}
    )

    assert result2["type"] == "form"
    assert result2["errors"] == {"url": "cannot_connect"}


async def test_options_flow_saves_reachable_new_url(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, mock_config_entry: MockConfigEntry
) -> None:
    entry = mock_config_entry
    entry.add_to_hass(hass)
    aioclient_mock.get("http://new.example.com/api/status", json={"ok": True})

    result = await hass.config_entries.options.async_init(entry.entry_id)
    result2 = await hass.config_entries.options.async_configure(
        result["flow_id"], {"url": "http://new.example.com"}
    )

    assert result2["type"] == "create_entry"
    assert result2["data"]["url"] == "http://new.example.com"


async def test_options_flow_offers_only_the_url(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry
) -> None:
    """#433: Home Assistant integrations must not make the polling interval configurable."""
    entry = mock_config_entry
    entry.add_to_hass(hass)

    result = await hass.config_entries.options.async_init(entry.entry_id)

    assert result["type"] == "form"
    assert [str(key) for key in result["data_schema"].schema] == ["url"]


async def test_options_save_drops_a_stored_scan_interval(hass: HomeAssistant) -> None:
    url = "http://glp.example.com"
    entry = MockConfigEntry(domain=DOMAIN, data={"url": url}, options={"url": url, "scan_interval": 15})
    entry.add_to_hass(hass)

    result = await hass.config_entries.options.async_init(entry.entry_id)
    result2 = await hass.config_entries.options.async_configure(result["flow_id"], {"url": url})

    assert result2["type"] == "create_entry"
    assert entry.options == {"url": url}


async def test_stored_scan_interval_is_ignored_on_setup(
    hass: HomeAssistant, strict_aioclient_mock: AiohttpClientMocker
) -> None:
    """An entry saved by an older version with a custom interval still sets up, at the fixed default."""
    url = "http://glp.example.com"
    mock_all_coordinator_endpoints(strict_aioclient_mock, url)
    entry = MockConfigEntry(domain=DOMAIN, data={"url": url}, options={"scan_interval": 15})
    entry.add_to_hass(hass)

    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    assert entry.runtime_data.data.update_interval == timedelta(seconds=SCAN_INTERVAL_SECONDS)


def test_every_translation_has_invalid_url() -> None:
    translations = (
        Path(__file__).resolve().parents[1]
        / "custom_components"
        / "gaggiuino_profiler"
        / "translations"
    )
    files = sorted(translations.glob("*.json"))
    assert files

    for path in files:
        data = json.loads(path.read_text(encoding="utf-8"))
        assert data["config"]["error"]["invalid_url"], path.name
        assert "error" not in data["options"]["step"]["init"], path.name
        assert data["options"]["error"]["invalid_url"], path.name
        assert data["options"]["error"]["cannot_connect"], path.name
