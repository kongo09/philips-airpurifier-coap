"""AC3420: the preset is read back while the humidifier owns NEW2_MODE_C."""

from types import SimpleNamespace

import pytest

from custom_components.philips_airpurifier_coap.const import PhilipsApi
from custom_components.philips_airpurifier_coap.philips import PhilipsAC3420


def _fan(status: dict) -> PhilipsAC3420:
    fan = object.__new__(PhilipsAC3420)
    fan.coordinator = SimpleNamespace(status=status)
    fan._collect_available_preset_modes()
    return fan


@pytest.mark.parametrize(
    ("mode_b", "expected"),
    [(0, "auto"), (17, "sleep"), (18, "turbo"), (19, "medium")],
)
@pytest.mark.parametrize("mode_c", [1, 2, 3, 18, 25])
def test_preset_ignores_mode_c(mode_b: int, mode_c: int, expected: str) -> None:
    """Whatever the humidifier sets in NEW2_MODE_C, the preset follows NEW2_MODE_B."""
    fan = _fan({PhilipsApi.NEW2_POWER: 1, PhilipsApi.NEW2_MODE_B: mode_b, PhilipsApi.NEW2_MODE_C: mode_c})
    assert fan.preset_mode == expected


def test_no_preset_when_off_or_manual_speed() -> None:
    """Off, or a manual speed (NEW2_MODE_B 1-5), is no preset."""
    assert _fan({PhilipsApi.NEW2_POWER: 0, PhilipsApi.NEW2_MODE_B: 0, PhilipsApi.NEW2_MODE_C: 3}).preset_mode is None
    assert _fan({PhilipsApi.NEW2_POWER: 1, PhilipsApi.NEW2_MODE_B: 2, PhilipsApi.NEW2_MODE_C: 2}).preset_mode is None
