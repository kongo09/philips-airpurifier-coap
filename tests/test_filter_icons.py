"""The icon of a filter tells what to do, and only shortly before it is due."""

from unittest.mock import MagicMock

import pytest

from custom_components.philips_airpurifier_coap.config_entry_data import ConfigEntryData
from custom_components.philips_airpurifier_coap.const import FILTER_TYPES, ICON, FanAttributes, PhilipsApi
from custom_components.philips_airpurifier_coap.model import DeviceInformation
from custom_components.philips_airpurifier_coap.sensor import PhilipsFilterSensor


def _icon(kind: str, hours: int, total: int | None) -> str:
    status = {kind: hours, PhilipsApi.DEVICE_ID: "abc", PhilipsApi.WIFI_VERSION: "test"}
    if total:
        status[FILTER_TYPES[kind][FanAttributes.TOTAL]] = total
    data = ConfigEntryData(
        device_information=DeviceInformation(host="192.0.2.1", mac=None, model="AC2729", name="Test", device_id="abc"),
        coordinator=MagicMock(status=status),
        latest_status=status,
        client=MagicMock(),
    )
    return PhilipsFilterSensor(MagicMock(), MagicMock(), data, kind).icon


@pytest.mark.parametrize("kind", FILTER_TYPES)
@pytest.mark.parametrize(("total", "low", "fine"), [(4800, 432, 480), (None, 71, 72)], ids=["percent", "hours"])
def test_filter_icon(kind: str, total: int | None, low: int, fine: int) -> None:
    """The icon changes below 10%, or below 72 hours without a total. Pre-filters are cleaned, others replaced."""
    is_pre_filter = FILTER_TYPES[kind][FanAttributes.LABEL] == FanAttributes.FILTER_PRE
    due = ICON.PREFILTER_CLEANING if is_pre_filter else ICON.FILTER_REPLACEMENT

    assert _icon(kind, low, total) == due
    assert _icon(kind, 0, total) == due
    assert _icon(kind, fine, total) != due
