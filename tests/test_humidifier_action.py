"""Humidifier action, using values from statuses that owners reported."""

from unittest.mock import Mock

import pytest

from custom_components.philips_airpurifier_coap.config_entry_data import ConfigEntryData
from custom_components.philips_airpurifier_coap.const import PhilipsApi
from custom_components.philips_airpurifier_coap.humidifier import PhilipsHumidifier
from custom_components.philips_airpurifier_coap.model import DeviceInformation

EMPTY_TANK = -16128


def _action(humidifier: str, **fields: int | str) -> str:
    """Return the action for a status."""
    status = {PhilipsApi.DEVICE_ID: "test", PhilipsApi.WIFI_VERSION: "test", **fields}
    data = ConfigEntryData(
        DeviceInformation("AC3737", "Test", "test", "test.invalid"), Mock(), Mock(status=status), status
    )
    return PhilipsHumidifier(Mock(), Mock(), data, humidifier, {}).action


@pytest.mark.parametrize(
    ("function", "mode", "speed"),
    [
        # AC3737: Auto, Speed 1, Speed 2, Sleep, Turbo
        *((4, mode, speed) for mode, speed in ((0, 5), (1, 1), (2, 2), (17, 5), (18, 4))),
        # AC3420 and AC3421: Auto, all speeds, Sleep, Turbo, Medium
        *(
            (16, mode, speed)
            for mode, speed in ((0, 2), (1, 1), (2, 2), (3, 3), (4, 4), (5, 18), (17, 1), (18, 18), (19, 3))
        ),
    ],
)
def test_action_does_not_depend_on_the_fan_speed(function: int, mode: int, speed: int) -> None:
    """D0310D is the fan speed, D0310A tells whether the device humidifies."""
    fields = {"D0310C": mode, "D0310D": speed}
    assert _action(PhilipsApi.NEW2_HUMIDITY_TARGET, D0310A=function, D03240=0, **fields) == "humidifying"
    assert _action(PhilipsApi.NEW2_HUMIDITY_TARGET, D0310A=2, D03240=0, **fields) == "idle"


@pytest.mark.parametrize(("function", "action"), [(1, "idle"), (2, "idle"), (3, "idle"), (4, "humidifying")])
def test_other_functions_do_not_humidify(function: int, action: str) -> None:
    """AMF970: fan, circulation and heating are functions of the same device."""
    assert _action(PhilipsApi.NEW2_HUMIDITY_TARGET3, D03102=1, D0310A=function) == action


@pytest.mark.parametrize(
    ("humidifier", "fields", "error_key"),
    [
        (PhilipsApi.HUMIDITY_TARGET, {"func": "PH"}, "err"),
        (PhilipsApi.NEW2_HUMIDITY_TARGET, {"D0310A": 4}, "D03240"),
        (PhilipsApi.NEW2_HUMIDITY_TARGET2, {"D03102": 1}, "D03240"),
        (PhilipsApi.NEW2_HUMIDITY_TARGET3, {"D0310A": 4}, "D03240"),
    ],
)
def test_empty_tank(humidifier: str, fields: dict, error_key: str) -> None:
    """A device without water can't humidify."""
    assert _action(humidifier, **fields) == "humidifying"
    assert _action(humidifier, **fields, **{error_key: 0}) == "humidifying"
    assert _action(humidifier, **fields, **{error_key: EMPTY_TANK}) == "idle"
    assert _action(humidifier, **fields, **{error_key: 49408}) == "idle"
