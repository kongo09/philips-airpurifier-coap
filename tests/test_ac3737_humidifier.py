"""Humidifier action on the AC3737/10 with a shared fan and water tank."""

from types import SimpleNamespace

import pytest

from custom_components.philips_airpurifier_coap.const import PhilipsApi
from custom_components.philips_airpurifier_coap.humidifier import PhilipsHumidifier


def _humidifier(model: str = "AC3737", **fields: int) -> PhilipsHumidifier:
    status = {
        "DeviceId": "test",
        "WifiVersion": "1.0.4",
        "D03102": 1,
        "D0310A": 4,
        "D0310D": 1,
        "D03125": 51,
        "D03128": 60,
        "D03240": 0,
        **fields,
    }
    data = SimpleNamespace(
        device_information=SimpleNamespace(model=model, device_id="test", name="Philips", mac=None),
        coordinator=SimpleNamespace(status=status),
        latest_status=status,
    )
    return PhilipsHumidifier(None, None, data, PhilipsApi.NEW2_HUMIDITY_TARGET, [])


@pytest.mark.parametrize(("mode", "speed"), [(0, 5), (17, 5), (1, 1), (2, 2), (18, 4)])
def test_humidifying_across_fan_modes(mode: int, speed: int) -> None:
    """Auto, Sleep, Speed 1, Speed 2 and Turbo all allow humidification."""
    assert _humidifier(D0310C=mode, D0310D=speed).action == "humidifying"


@pytest.mark.parametrize(
    ("fields", "expected"),
    [
        ({"D03102": 0}, "off"),
        ({"D0310A": 2}, "idle"),
        ({"D03240": -16128}, "idle"),
        ({"D03125": 60}, "idle"),
        ({"D03128": 40}, "idle"),
    ],
)
def test_speed_one_does_not_imply_humidification(fields: dict, expected: str) -> None:
    assert _humidifier(**fields).action == expected


def test_incomplete_status() -> None:
    entity = _humidifier()
    del entity.coordinator.status["D03125"]
    assert entity.action is None


def test_ac3420_keeps_its_function_mapping() -> None:
    assert _humidifier("AC3420", D0310D=5).action == "idle"
    assert _humidifier("AC3420", D0310D=1).action == "humidifying"
