"""Tests for sensors which report a level instead of a measured quantity."""

from unittest.mock import MagicMock

import pytest
from homeassistant.components.sensor import SensorStateClass

from custom_components.philips_airpurifier_coap.config_entry_data import ConfigEntryData
from custom_components.philips_airpurifier_coap.const import PhilipsApi
from custom_components.philips_airpurifier_coap.model import DeviceInformation
from custom_components.philips_airpurifier_coap.sensor import PhilipsSensor


@pytest.mark.parametrize("kind", [PhilipsApi.TOTAL_VOLATILE_ORGANIC_COMPOUNDS, PhilipsApi.NEW2_GAS])
def test_level_sensor_has_no_unit(kind: str) -> None:
    """TVOC and gas are levels: no unit, but still usable for statistics."""
    status = {kind: 2, PhilipsApi.DEVICE_ID: "abc", PhilipsApi.WIFI_VERSION: "AWS_Philips_AIR@75.3"}
    data = ConfigEntryData(
        device_information=DeviceInformation(host="192.0.2.1", mac=None, model="AC3033", name="Test", device_id="abc"),
        coordinator=MagicMock(status=status),
        latest_status=status,
        client=MagicMock(),
    )

    sensor = PhilipsSensor(MagicMock(), MagicMock(), data, kind)

    assert sensor.native_unit_of_measurement is None
    assert sensor.device_class is None
    assert sensor.state_class is SensorStateClass.MEASUREMENT
    assert sensor.native_value == 2
