"""AC0950/AC0951: the preset is read back while auto changes the fan speed."""

from types import SimpleNamespace

import pytest

from custom_components.philips_airpurifier_coap.const import PhilipsApi
from custom_components.philips_airpurifier_coap.philips import PhilipsAC0950, PhilipsAC0951


def _fan(cls: type, status: dict) -> PhilipsAC0950:
    fan = object.__new__(cls)
    fan.coordinator = SimpleNamespace(status=status)
    fan._collect_available_preset_modes()
    return fan


@pytest.mark.parametrize("cls", [PhilipsAC0950, PhilipsAC0951])
@pytest.mark.parametrize("fan_speed", [1, 2, 3, 18])
def test_auto_preset_at_any_fan_speed(cls: type, fan_speed: int) -> None:
    """In auto the device picks the fan speed (NEW2_MODE_C) itself; the preset stays auto."""
    fan = _fan(cls, {PhilipsApi.NEW2_POWER: 1, PhilipsApi.NEW2_MODE_B: 0, PhilipsApi.NEW2_MODE_C: fan_speed})
    assert fan.preset_mode == "auto"


@pytest.mark.parametrize(
    ("mode_b", "mode_c", "expected"),
    [(0, 1, "auto"), (17, 1, "sleep"), (18, 18, "turbo"), (19, 2, "medium")],
)
def test_fixed_presets_unchanged(mode_b: int, mode_c: int, expected: str) -> None:
    """The presets with a fixed fan speed are read back as before."""
    fan = _fan(
        PhilipsAC0951, {PhilipsApi.NEW2_POWER: 1, PhilipsApi.NEW2_MODE_B: mode_b, PhilipsApi.NEW2_MODE_C: mode_c}
    )
    assert fan.preset_mode == expected


def test_no_preset_when_off() -> None:
    """Off is no preset."""
    fan = _fan(PhilipsAC0951, {PhilipsApi.NEW2_POWER: 0, PhilipsApi.NEW2_MODE_B: 0, PhilipsApi.NEW2_MODE_C: 2})
    assert fan.preset_mode is None
