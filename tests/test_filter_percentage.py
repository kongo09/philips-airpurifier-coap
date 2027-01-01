"""Remaining life of a filter in percent."""

from unittest.mock import MagicMock

import pytest

from custom_components.philips_airpurifier_coap.config_entry_data import ConfigEntryData
from custom_components.philips_airpurifier_coap.const import PhilipsApi
from custom_components.philips_airpurifier_coap.model import DeviceInformation
from custom_components.philips_airpurifier_coap.sensor import PhilipsFilterSensor


@pytest.mark.parametrize(
    ("hours", "percent"),
    [(720, 100), (719, 100), (360, 50), (11, 2), (10, 1), (4, 1), (3, 1), (1, 1), (0, 0)],
)
def test_percentage(hours: int, percent: int) -> None:
    """A filter only shows 0 % when no time is left, see #413."""
    status = {
        PhilipsApi.DEVICE_ID: "test",
        PhilipsApi.WIFI_VERSION: "test",
        PhilipsApi.FILTER_PRE: hours,
        PhilipsApi.FILTER_PRE_TOTAL: 720,
    }
    data = ConfigEntryData(
        DeviceInformation("AC2729", "Test", "test", "test.invalid"), MagicMock(), MagicMock(status=status), status
    )
    assert PhilipsFilterSensor(MagicMock(), MagicMock(), data, PhilipsApi.FILTER_PRE).native_value == percent
