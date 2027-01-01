"""The target humidity moves in the steps of the device."""

from unittest.mock import AsyncMock, Mock

import pytest

from custom_components.philips_airpurifier_coap.config_entry_data import ConfigEntryData
from custom_components.philips_airpurifier_coap.const import PhilipsApi
from custom_components.philips_airpurifier_coap.humidifier import PhilipsHumidifier
from custom_components.philips_airpurifier_coap.model import DeviceInformation


@pytest.mark.parametrize(
    ("humidifier", "step", "requested", "expected"),
    [
        (PhilipsApi.HUMIDITY_TARGET, 10, 57, 60),
        (PhilipsApi.NEW2_HUMIDITY_TARGET, 10, 57, 60),
        (PhilipsApi.NEW2_HUMIDITY_TARGET2, 5, 57, 55),
    ],
)
async def test_target_humidity_step(hass, humidifier, step, requested, expected) -> None:
    """The entity shows the rounded value that was sent, not the requested one."""
    key = humidifier.partition("#")[0]
    status = {key: 40, PhilipsApi.DEVICE_ID: "test", PhilipsApi.WIFI_VERSION: "test"}
    coordinator = Mock(status=status, set_control_value=AsyncMock())
    data = ConfigEntryData(
        DeviceInformation("AC3420", "Test", "test", "test.invalid"),
        Mock(),
        coordinator,
        status,
    )
    entity = PhilipsHumidifier(hass, Mock(), data, humidifier, {})
    entity._handle_coordinator_update = Mock()

    await entity.async_set_humidity(requested)

    coordinator.set_control_value.assert_awaited_once_with(key, expected)
    assert entity.target_humidity == expected
    assert entity.capability_attributes["target_humidity_step"] == step
