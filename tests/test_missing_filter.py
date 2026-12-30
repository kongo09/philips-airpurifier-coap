"""A filter that the device doesn't have gets no sensor."""

from unittest.mock import MagicMock

import pytest

from custom_components.philips_airpurifier_coap.config_entry_data import ConfigEntryData
from custom_components.philips_airpurifier_coap.const import DOMAIN, FanAttributes, PhilipsApi
from custom_components.philips_airpurifier_coap.model import DeviceInformation
from custom_components.philips_airpurifier_coap.sensor import PhilipsFilterSensor, async_setup_entry


@pytest.mark.parametrize(
    ("model", "filter_type", "hours", "expected"),
    [("AC2729", "C7", 4649, True), ("AC3033", "none", 65535, False), ("AC2939", "none", 0, False)],
)
async def test_missing_filter(model: str, filter_type: str, hours: int, expected: bool) -> None:
    """The type tells if there is an active carbon filter, the hours can be anything."""
    status = {
        PhilipsApi.DEVICE_ID: "abc",
        PhilipsApi.WIFI_VERSION: "test",
        PhilipsApi.FILTER_HEPA: 1488,
        PhilipsApi.FILTER_HEPA_TYPE: "A3",
        PhilipsApi.FILTER_ACTIVE_CARBON: hours,
        PhilipsApi.FILTER_ACTIVE_CARBON_TYPE: filter_type,
    }
    data = ConfigEntryData(
        device_information=DeviceInformation(host="192.0.2.1", mac=None, model=model, name="Test", device_id="abc"),
        coordinator=MagicMock(status=status),
        latest_status=status,
        client=MagicMock(),
    )
    entry = MagicMock(entry_id="test")
    entities = []

    await async_setup_entry(
        MagicMock(data={DOMAIN: {"test": data}}), entry, lambda added, **kwargs: entities.extend(added)
    )

    filters = {entity.translation_key for entity in entities if isinstance(entity, PhilipsFilterSensor)}
    assert FanAttributes.FILTER_HEPA in filters
    assert (FanAttributes.FILTER_ACTIVE_CARBON in filters) is expected
