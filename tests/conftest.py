"""Global fixtures for the glp-integration test suite."""
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.syrupy import HomeAssistantSnapshotExtension
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker
from syrupy.assertion import SnapshotAssertion

from custom_components.gaggiuino_profiler.const import DOMAIN
from tests.common import MOCK_URL, fail_on_unmatched_requests, record_unmatched_requests

pytest_plugins = "pytest_homeassistant_custom_component"


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations: None):
    yield


@pytest.fixture(autouse=True)
def _fail_on_unmatched_requests(request: pytest.FixtureRequest):
    """Fail the test if it reaches an endpoint it did not mock.

    Runs for every test that takes aioclient_mock, directly or through
    strict_aioclient_mock. An unmocked URL raises inside whatever code called
    it, so the failure surfaces as an unrelated-looking setup or refresh error
    unless the request itself is named: this fixture records those
    aioclient_mock assertions and fails at teardown with the method and URL of
    each one.

    Autouse, so a new test file cannot silently lose the guard by forgetting
    the fixture argument. Tests that do not use aioclient_mock at all are left
    alone -- pulling the fixture in would install the client-session mock for
    them too. `@pytest.mark.allow_unmatched_requests` opts a single test out;
    only the guard's own tests in test_strict_aioclient_mock.py need that.
    """
    if "aioclient_mock" not in request.fixturenames or request.node.get_closest_marker(
        "allow_unmatched_requests"
    ):
        yield
        return
    aioclient_mock = request.getfixturevalue("aioclient_mock")
    with record_unmatched_requests(aioclient_mock) as unmatched:
        yield
    fail_on_unmatched_requests(unmatched)


@pytest.fixture
def snapshot(snapshot: SnapshotAssertion) -> SnapshotAssertion:
    """Always use the Home Assistant extension, which stores in tests/snapshots.

    syrupy and the Home Assistant plugin both define `snapshot` and read
    different folders; without this the plugin load order decides (#443).
    """
    return snapshot.use_extension(HomeAssistantSnapshotExtension)


@pytest.fixture
def strict_aioclient_mock(aioclient_mock: AiohttpClientMocker) -> AiohttpClientMocker:
    """Name the guard explicitly at the call site.

    The guard itself is autouse now, so this is an alias: test files that
    already spell out `strict_aioclient_mock` keep working unchanged.
    """
    return aioclient_mock


@pytest.fixture
def mock_config_entry() -> MockConfigEntry:
    """A GLP config entry as the manual config flow creates it.

    Not added to hass: the test calls `mock_config_entry.add_to_hass(hass)`
    itself, after it has mocked the endpoints. Tests that need other data
    (another URL, options, a stored install id) build their own entry.
    """
    return MockConfigEntry(
        domain=DOMAIN,
        title="glp.example.com",
        data={"url": MOCK_URL},
        unique_id=MOCK_URL,
    )
