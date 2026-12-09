"""Tests for the unmocked-request guard itself (#238).

The guard exists because a coordinator can stop at an unmocked URL without the
test noticing: aioclient's AssertionError either disappears into a broad
`except Exception` or fails the setup with a generic retry, and either way a
test that forgot an endpoint can still assert against fallback data. These
tests pin the guard's own behaviour -- a run that leaves an endpoint unmocked
is reported, a fully mocked one is not.
"""
import pytest
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.gaggiuino_profiler.const import DOMAIN
from tests.common import (
    fail_on_unmatched_requests,
    format_unmatched_requests,
    mock_all_coordinator_endpoints,
    record_unmatched_requests,
)

URL = "http://glp.example.com"


async def _setup(hass: HomeAssistant) -> bool:
    entry = MockConfigEntry(domain=DOMAIN, data={"url": URL})
    entry.add_to_hass(hass)
    # A narrowed catch no longer hides an unmocked URL, so an unexpected
    # failure here shows up as a failed (not raised) setup -- the guard below
    # is what names the request.
    ok = await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return ok


@pytest.mark.allow_unmatched_requests
async def test_guard_records_an_endpoint_the_coordinator_swallowed(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """The data coordinator treats /api/maintenance as best-effort: it reads
    it through _fetch_optional, so a transport failure is swallowed. A request
    the mock never registered still has to be reported, whichever way the
    coordinator handles the failure."""
    mock_all_coordinator_endpoints(aioclient_mock, URL, skip=("maintenance",))

    with record_unmatched_requests(aioclient_mock) as unmatched:
        _ = await _setup(hass)

    assert unmatched == [f"GET {URL}/api/maintenance"]


@pytest.mark.allow_unmatched_requests
async def test_guard_fails_the_test_with_the_unmatched_request(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    mock_all_coordinator_endpoints(aioclient_mock, URL, skip=("maintenance",))

    with record_unmatched_requests(aioclient_mock) as unmatched:
        _ = await _setup(hass)

    with pytest.raises(pytest.fail.Exception) as failure:
        fail_on_unmatched_requests(unmatched)

    assert f"GET {URL}/api/maintenance" in str(failure.value)


async def test_guard_stays_quiet_when_every_endpoint_is_mocked(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    mock_all_coordinator_endpoints(aioclient_mock, URL)

    with record_unmatched_requests(aioclient_mock) as unmatched:
        assert await _setup(hass)

    assert unmatched == []
    fail_on_unmatched_requests(unmatched)  # must not raise


def test_format_unmatched_requests_lists_each_request_once() -> None:
    reported = format_unmatched_requests([f"GET {URL}/api/maintenance"] * 3)

    assert reported.count(f"GET {URL}/api/maintenance") == 1
