"""Tests for auth.py: GlpAuth (#67's lazy-fetch + cache token object,
extracted out of GlpDataCoordinator._headers)."""
import asyncio

import aiohttp
import pytest
import yarl
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.update_coordinator import UpdateFailed
from multidict import CIMultiDict, CIMultiDictProxy
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.gaggiuino_profiler.auth import GlpAuth
from custom_components.gaggiuino_profiler.coordinator import GlpDataCoordinator
from custom_components.gaggiuino_profiler.live_coordinator import GlpLiveCoordinator
from custom_components.gaggiuino_profiler.machine_coordinator import GlpMachineCoordinator
from custom_components.gaggiuino_profiler.settings_coordinator import GlpSettingsCoordinator
from tests.common import mock_all_coordinator_endpoints

URL = "http://glp.local:8099"


class _FakeResponse:
    def __init__(self, status: int = 200, payload: dict | None = None) -> None:
        self.status = status
        self._payload = payload or {}

    def raise_for_status(self) -> None:
        if self.status >= 400:
            raise aiohttp.ClientResponseError(
                request_info=None, history=None, status=self.status
            )

    async def json(self) -> dict:
        return self._payload


class _FakeRequest:
    def __init__(self, response: _FakeResponse) -> None:
        self._response = response

    async def __aenter__(self) -> _FakeResponse:
        return self._response

    async def __aexit__(self, *exc_info: object) -> bool:
        return False


class _FakeSession:
    """Scripted token and POST responses that records the sent headers."""

    def __init__(
        self,
        tokens: list[str | None] | None = None,
        post_statuses: list[int] | None = None,
    ) -> None:
        self._tokens = list(tokens or [])
        self._post_statuses = list(post_statuses or [])
        self.token_calls = 0
        self.posts: list[dict[str, str]] = []

    def get(self, url: str, *, timeout: object = None) -> _FakeRequest:
        self.token_calls += 1
        token = self._tokens.pop(0) if self._tokens else None
        payload = {"apiToken": token} if token else {}
        return _FakeRequest(_FakeResponse(payload=payload))

    def request(
        self,
        method: str,
        url: str,
        *,
        json: dict | None = None,
        headers: dict | None = None,
        timeout: object = None,
    ) -> _FakeRequest:
        self.posts.append(headers or {})
        status = self._post_statuses.pop(0) if self._post_statuses else 200
        return _FakeRequest(_FakeResponse(status=status))


async def test_headers_fetches_and_caches_token(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker) -> None:
    aioclient_mock.get("http://glp.local:8099/api/token", json={"apiToken": "tok-123"})
    session = async_get_clientsession(hass)
    auth = GlpAuth(session, "http://glp.local:8099")

    headers = await auth.headers()
    assert headers == {"X-GLP-Token": "tok-123"}

    # Second call must not issue a second request — the token is cached.
    headers_again = await auth.headers()
    assert headers_again == {"X-GLP-Token": "tok-123"}
    assert len(aioclient_mock.mock_calls) == 1


async def test_headers_empty_when_token_endpoint_errors(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    aioclient_mock.get("http://glp.local:8099/api/token", status=500)
    session = async_get_clientsession(hass)
    auth = GlpAuth(session, "http://glp.local:8099")

    assert await auth.headers() == {}


async def test_headers_empty_when_token_endpoint_unreachable(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    aioclient_mock.get("http://glp.local:8099/api/token", exc=aiohttp.ClientConnectionError)
    session = async_get_clientsession(hass)
    auth = GlpAuth(session, "http://glp.local:8099")

    assert await auth.headers() == {}


async def test_parallel_headers_fetch_token_once(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker) -> None:
    aioclient_mock.get(f"{URL}/api/token", json={"apiToken": "tok-123"})
    auth = GlpAuth(async_get_clientsession(hass), URL)

    first, second = await asyncio.gather(auth.headers(), auth.headers())

    assert first == second == {"X-GLP-Token": "tok-123"}
    assert len(aioclient_mock.mock_calls) == 1


async def test_post_retries_once_with_fresh_token_on_401() -> None:
    session = _FakeSession(tokens=["old-token", "new-token"], post_statuses=[401, 200])
    auth = GlpAuth(session, URL)

    await auth.post("/api/machine/tare", json={})

    assert session.token_calls == 2
    assert session.posts == [
        {"X-GLP-Token": "old-token"},
        {"X-GLP-Token": "new-token"},
    ]


async def test_post_gives_up_after_second_401() -> None:
    session = _FakeSession(tokens=["old-token", "new-token"], post_statuses=[401, 401])
    auth = GlpAuth(session, URL)

    with pytest.raises(HomeAssistantError) as exc_info:
        await auth.post("/api/machine/tare", json={})

    assert exc_info.value.translation_key == "app_request_rejected"
    assert exc_info.value.translation_placeholders == {"status": "401"}
    assert len(session.posts) == 2


async def test_failed_post_never_logs_the_token(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, caplog: pytest.LogCaptureFixture
) -> None:
    aioclient_mock.get(f"{URL}/api/token", json={"apiToken": "tok-123"})
    url = yarl.URL(f"{URL}/api/machine/tare")
    headers = CIMultiDictProxy(CIMultiDict({"X-GLP-Token": "tok-123"}))
    error = aiohttp.ClientResponseError(aiohttp.RequestInfo(url, "POST", headers, url), (), status=500)
    assert "tok-123" in repr(error)
    aioclient_mock.post(str(url), exc=error)

    with pytest.raises(HomeAssistantError):
        await GlpAuth(async_get_clientsession(hass), URL).post("/api/machine/tare", json={})

    assert "GLP request failed: /api/machine/tare HTTP 500" in caplog.text
    assert "tok-123" not in caplog.text


async def test_reject_if_unauthorized_drops_the_token_only_on_401() -> None:
    session = _FakeSession(tokens=["tok-123", "tok-456"])
    auth = GlpAuth(session, URL)
    assert await auth.headers() == {"X-GLP-Token": "tok-123"}

    def http_error(status: int) -> aiohttp.ClientResponseError:
        return aiohttp.ClientResponseError(request_info=None, history=None, status=status)

    assert auth.reject_if_unauthorized(http_error(500)) is False
    assert auth.reject_if_unauthorized(aiohttp.ClientConnectionError("boom")) is False
    assert await auth.headers() == {"X-GLP-Token": "tok-123"}
    assert session.token_calls == 1

    assert auth.reject_if_unauthorized(http_error(401)) is True
    assert await auth.headers() == {"X-GLP-Token": "tok-456"}
    assert session.token_calls == 2


@pytest.mark.parametrize(
    "error",
    [aiohttp.ClientConnectionError("connection lost"), TimeoutError("timed out")],
)
async def test_post_wraps_aiohttp_errors(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, error: Exception
) -> None:
    aioclient_mock.get(f"{URL}/api/token", json={"apiToken": "tok-123"})
    aioclient_mock.post(f"{URL}/api/machine/tare", exc=error)
    auth = GlpAuth(async_get_clientsession(hass), URL)

    with pytest.raises(HomeAssistantError) as exc_info:
        await auth.post("/api/machine/tare", json={})

    assert exc_info.value.translation_key == "app_unreachable"
    assert not exc_info.value.translation_placeholders
    assert exc_info.value.__cause__ is error
    assert "connection lost" not in str(exc_info.value)


async def test_post_reports_the_rejecting_http_status(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    aioclient_mock.get(f"{URL}/api/token", json={"apiToken": "tok-123"})
    aioclient_mock.post(f"{URL}/api/machine/tare", status=502)
    auth = GlpAuth(async_get_clientsession(hass), URL)

    with pytest.raises(HomeAssistantError) as exc_info:
        await auth.post("/api/machine/tare", json={})

    assert exc_info.value.translation_key == "app_request_rejected"
    assert exc_info.value.translation_placeholders == {"status": "502"}
    assert isinstance(exc_info.value.__cause__, aiohttp.ClientResponseError)


async def test_data_coordinator_401_on_shots_invalidates_cached_token(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    # The app serves /api/status without a token, so the 401 for a stale token
    # comes on the other requests -- /shots.json here (#390).
    mock_all_coordinator_endpoints(aioclient_mock, URL, statuses={"shots": 401})
    token_session = _FakeSession(tokens=["old-token", "new-token"])
    auth = GlpAuth(token_session, URL)
    coordinator = GlpDataCoordinator(
        hass, async_get_clientsession(hass), URL, auth=auth
    )
    assert await coordinator.auth.headers() == {"X-GLP-Token": "old-token"}

    with pytest.raises(UpdateFailed) as exc_info:
        await coordinator._async_update_data()
    await hass.async_block_till_done()

    assert exc_info.value.translation_key == "token_rejected"
    # The stale header is gone, so the next poll fetches the new token.
    assert await coordinator.auth.headers() == {"X-GLP-Token": "new-token"}
    assert token_session.token_calls == 2


async def test_data_coordinator_401_on_optional_fetch_invalidates_cached_token(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """An optional endpoint answering 401 must drop the token too, without
    failing the whole update (its failure stays a fallback to the default)."""
    mock_all_coordinator_endpoints(aioclient_mock, URL, statuses={"version": 401})
    token_session = _FakeSession(tokens=["old-token", "new-token"])
    auth = GlpAuth(token_session, URL)
    coordinator = GlpDataCoordinator(
        hass, async_get_clientsession(hass), URL, auth=auth
    )
    assert await coordinator.auth.headers() == {"X-GLP-Token": "old-token"}

    data = await coordinator._async_update_data()
    await hass.async_block_till_done()

    assert data["machine_status"] == "online"
    assert await coordinator.auth.headers() == {"X-GLP-Token": "new-token"}
    assert token_session.token_calls == 2


async def test_live_coordinator_401_invalidates_cached_token(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    mock_all_coordinator_endpoints(aioclient_mock, URL, statuses={"live_data": 401})
    token_session = _FakeSession(tokens=["old-token", "new-token"])
    auth = GlpAuth(token_session, URL)
    coordinator = GlpLiveCoordinator(
        hass, async_get_clientsession(hass), URL, auth
    )
    assert await coordinator._auth.headers() == {"X-GLP-Token": "old-token"}

    with pytest.raises(UpdateFailed) as exc_info:
        await coordinator._async_update_data()
    await hass.async_block_till_done()

    assert exc_info.value.translation_key == "token_rejected"
    assert await coordinator._auth.headers() == {"X-GLP-Token": "new-token"}
    assert token_session.token_calls == 2


async def test_live_coordinator_event_stream_401_invalidates_cached_token(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    mock_all_coordinator_endpoints(aioclient_mock, URL, statuses={"events": 401})
    token_session = _FakeSession(tokens=["old-token", "new-token"])
    auth = GlpAuth(token_session, URL)
    coordinator = GlpLiveCoordinator(
        hass, async_get_clientsession(hass), URL, auth
    )
    assert await coordinator._auth.headers() == {"X-GLP-Token": "old-token"}

    with pytest.raises(aiohttp.ClientResponseError):
        await coordinator._sse_connect_once()
    await hass.async_block_till_done()

    # The next reconnect fetches a fresh token.
    assert await coordinator._auth.headers() == {"X-GLP-Token": "new-token"}
    assert token_session.token_calls == 2


async def test_machine_coordinator_401_invalidates_cached_token(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    mock_all_coordinator_endpoints(aioclient_mock, URL, statuses={"machine_status": 401})
    token_session = _FakeSession(tokens=["old-token", "new-token"])
    auth = GlpAuth(token_session, URL)
    coordinator = GlpMachineCoordinator(
        hass, async_get_clientsession(hass), URL, auth
    )
    assert await coordinator.auth.headers() == {"X-GLP-Token": "old-token"}

    with pytest.raises(UpdateFailed) as exc_info:
        await coordinator._async_update_data()
    await hass.async_block_till_done()

    assert exc_info.value.translation_key == "token_rejected"
    assert await coordinator.auth.headers() == {"X-GLP-Token": "new-token"}
    assert token_session.token_calls == 2


async def test_settings_coordinator_401_invalidates_cached_token(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    mock_all_coordinator_endpoints(aioclient_mock, URL, statuses={"settings": 401})
    token_session = _FakeSession(tokens=["old-token", "new-token"])
    auth = GlpAuth(token_session, URL)
    coordinator = GlpSettingsCoordinator(
        hass, async_get_clientsession(hass), URL, auth
    )
    assert await coordinator.auth.headers() == {"X-GLP-Token": "old-token"}

    assert await coordinator._async_update_data() == {}
    await hass.async_block_till_done()

    assert await coordinator.auth.headers() == {"X-GLP-Token": "new-token"}
    assert token_session.token_calls == 2


async def test_token_request_has_no_authorization_header(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The token request carries no Authorization header, even with
    SUPERVISOR_TOKEN set and a LAN URL."""
    monkeypatch.setenv("SUPERVISOR_TOKEN", "super-secret")
    aioclient_mock.get("http://192.168.1.50:8099/api/token", json={"apiToken": "tok"})
    session = async_get_clientsession(hass)
    auth = GlpAuth(session, "http://192.168.1.50:8099")

    await auth.headers()

    sent_headers = aioclient_mock.mock_calls[0][3] or {}
    assert "Authorization" not in sent_headers


async def test_unreachable_app_raises_a_translated_update_failed(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """#433: no raw error text in the message, the cause stays attached."""
    mock_all_coordinator_endpoints(aioclient_mock, URL, statuses={"status": 500})
    coordinator = GlpDataCoordinator(hass, async_get_clientsession(hass), URL)

    with pytest.raises(UpdateFailed) as exc_info:
        await coordinator._async_update_data()

    err = exc_info.value
    assert err.translation_key == "app_unreachable"
    assert not err.translation_placeholders
    assert isinstance(err.__cause__, aiohttp.ClientResponseError)
    assert "500" not in str(err)


async def test_unreachable_machine_raises_machine_unreachable(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    mock_all_coordinator_endpoints(aioclient_mock, URL, statuses={"machine_status": 500})
    session = async_get_clientsession(hass)
    coordinator = GlpMachineCoordinator(hass, session, URL, GlpAuth(session, URL))

    with pytest.raises(UpdateFailed) as exc_info:
        await coordinator._async_update_data()

    assert exc_info.value.translation_key == "machine_unreachable"
    assert isinstance(exc_info.value.__cause__, aiohttp.ClientResponseError)
