"""Regression tests for the #109 review fix: the Gaggiuino REST API returns
some settings fields as real JSON booleans and others as the JSON *strings*
"true"/"false" (live-verified against gaggiuino/gaggiuino.github.io's
docs/rest-api/rest-api.md) -- boiler.brewDeltaState/dreamSteamState,
display.lcdDarkMode, scales.forcePredictive/hwScalesEnabled/btScalesEnabled,
led.state/disco.

`bool("false")` is `True` in Python (non-empty string), so a naive `bool(...)`
cast on one of these fields reported permanently ON regardless of the actual
value -- exactly the failure a test using real Python True/False mock data
would never catch. These tests build settings payloads with the string
representation on purpose."""
from typing import Any
from unittest.mock import MagicMock

import pytest

from custom_components.gaggiuino_profiler.gaggiuino_bool import (
    coerce_gaggiuino_bool,
    encode_gaggiuino_bool,
)
from custom_components.gaggiuino_profiler.light import GlpLedLight
from custom_components.gaggiuino_profiler.switch import SWITCHES, GlpMachineSwitch


def _make_entry():
    entry = MagicMock()
    entry.entry_id = "test_entry"
    entry.options = {}
    entry.data = {"url": "http://glp.local:8099"}
    return entry


# ── coerce_gaggiuino_bool ─────────────────────────────────────────────────


def test_coerce_real_bool_passes_through():
    assert coerce_gaggiuino_bool(True) is True
    assert coerce_gaggiuino_bool(False) is False


def test_coerce_string_false_is_false_not_truthy():
    # The bug: bool("false") is True in plain Python.
    assert coerce_gaggiuino_bool("false") is False


def test_coerce_string_true_is_true():
    assert coerce_gaggiuino_bool("true") is True


def test_coerce_is_case_and_whitespace_insensitive():
    assert coerce_gaggiuino_bool("FALSE") is False
    assert coerce_gaggiuino_bool(" True ") is True


def test_coerce_unrecognized_value_is_none():
    assert coerce_gaggiuino_bool(None) is None
    assert coerce_gaggiuino_bool("") is None
    assert coerce_gaggiuino_bool(123) is None


# ── encode_gaggiuino_bool ──────────────────────────────────────────────────


def test_encode_matches_string_representation_when_like_is_string():
    assert encode_gaggiuino_bool(True, like="false") == "true"
    assert encode_gaggiuino_bool(False, like="true") == "false"


def test_encode_stays_real_bool_when_like_is_bool_or_missing():
    assert encode_gaggiuino_bool(True, like=False) is True
    assert encode_gaggiuino_bool(False, like=None) is False


# ── GlpMachineSwitch.is_on with string-typed settings fields ──────────────


def _switch(key: str, settings: dict[str, Any]):
    coordinator = MagicMock()
    coordinator.data = {"scales": settings, "boiler": settings, "display": settings}
    description = next(d for d in SWITCHES if d.key == key)
    return GlpMachineSwitch(coordinator, _make_entry(), description)


@pytest.mark.parametrize(
    ("key", "settings", "expected"),
    [
        ("bt_scales_enabled", {"btScalesEnabled": "false"}, False),
        ("hw_scales_enabled", {"hwScalesEnabled": "true"}, True),
        # A real JSON bool still works.
        ("lcd_close_on_brew_off", {"lcdCloseOnBrewOff": False}, False),
    ],
)
def test_switch_is_on_reads_string_and_real_bools(
    key: str, settings: dict[str, str | bool], expected: bool
) -> None:
    assert _switch(key, settings).is_on is expected


# ── GlpLedLight.is_on/effect with string-typed settings fields ────────────


def _led_light(settings: dict[str, Any]):
    coordinator = MagicMock()
    coordinator.data = {"led": settings}
    return GlpLedLight(coordinator, _make_entry())


@pytest.mark.parametrize(("state", "expected"), [("false", False), ("true", True)])
def test_led_is_on_reads_the_string_state(state: str, expected: bool) -> None:
    assert _led_light({"state": state, "disco": "false"}).is_on is expected


@pytest.mark.parametrize(("disco", "expected"), [("false", "None"), ("true", "Disco")])
def test_led_effect_reads_the_string_disco_flag(disco: str, expected: str) -> None:
    assert _led_light({"state": "true", "disco": disco}).effect == expected
