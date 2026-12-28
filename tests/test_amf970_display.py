"""AMF970 display backlight tests using synthetic device data."""

from unittest.mock import AsyncMock, Mock, patch

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.philips_airpurifier_coap import light, select
from custom_components.philips_airpurifier_coap.config_entry_data import ConfigEntryData
from custom_components.philips_airpurifier_coap.const import DOMAIN, PhilipsApi
from custom_components.philips_airpurifier_coap.model import DeviceInformation


async def make_entities(hass, model="AMF970"):
    """Build both platforms through their real setup paths."""
    status = {
        PhilipsApi.DEVICE_ID: "test-device",
        PhilipsApi.WIFI_VERSION: "test-firmware",
        PhilipsApi.NEW2_MODEL_ID: f"{model}/10",
        "D03104": 101,
        "D03105": 101,
        "D0312D": 100,
    }
    client = Mock(set_control_value=AsyncMock(return_value=True))
    data = ConfigEntryData(
        DeviceInformation(model, "Test purifier", "test-device", "192.0.2.1"),
        client,
        Mock(status=status, client=client),
        status,
    )
    entry = MockConfigEntry(domain=DOMAIN, data={})
    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = data
    add_lights = Mock()
    add_selects = Mock()
    await light.async_setup_entry(hass, entry, add_lights)
    await select.async_setup_entry(hass, entry, add_selects)
    return add_lights.call_args.args[0], add_selects.call_args.args[0], client, status


@pytest.fixture
async def display(hass):
    """Provide an isolated display entity."""
    lights, selects, client, status = await make_entities(hass)
    assert not lights
    displays = [entity for entity in selects if isinstance(entity, select.PhilipsDisplayBacklightSelect)]
    assert len(displays) == 1
    with patch("custom_components.philips_airpurifier_coap.philips.PhilipsEntity.async_write_ha_state"):
        yield displays[0], client, status


def test_platform_registration(display):
    """Expose one select instead of the former light."""
    entity, _, _ = display
    assert entity.unique_id == "AMF970-test-device-d03105"
    assert entity.kind == "D03105"
    assert entity.options == ["off", "bright", "auto"]


@pytest.mark.parametrize(("mode", "option"), [(0, "off"), (123, "bright"), (101, "auto")])
def test_read_back_modes(display, mode, option):
    """Read the actual control field, not the delayed mirror."""
    entity, _, status = display
    status["D03105"] = mode
    assert entity.available
    assert entity.current_option == option


def test_missing_status_is_unavailable(display):
    """Missing or unknown display values must not crash the entity."""
    entity, _, status = display
    del status["D03105"]
    assert not entity.available
    assert entity.current_option is None
    status["D03105"] = 115
    assert not entity.available
    entity.coordinator.status = None
    assert not entity.available
    assert entity.current_option is None


@pytest.mark.parametrize(("option", "target"), [("off", 0), ("bright", 123), ("auto", 101)])
async def test_select_option(display, option, target):
    """Only confirmed modes are sent and only the display field is changed."""
    entity, client, status = display
    await entity.async_select_option(option)
    client.set_control_value.assert_awaited_once_with("D03105", target)
    assert status["D03105"] == target
    assert status["D03104"] == 101


async def test_invalid_option(display):
    """Do not send unsupported modes."""
    entity, client, _ = display
    with pytest.raises(ValueError):
        await entity.async_select_option("medium")
    client.set_control_value.assert_not_awaited()


async def test_failed_command_does_not_change_state(display):
    """Do not show the requested mode if the CoAP command fails."""
    entity, client, status = display
    client.set_control_value.return_value = False
    await entity.async_select_option("bright")
    assert status["D03105"] == 101
    assert entity.current_option == "auto"


async def test_amf870_unchanged(hass):
    """Do not change the existing AMF870 mapping."""
    lights, selects, _, _ = await make_entities(hass, "AMF870")
    assert len(lights) == 1
    assert type(lights[0]) is light.PhilipsLight
    assert lights[0].kind == "D0312D"
    assert not any(isinstance(entity, select.PhilipsDisplayBacklightSelect) for entity in selects)
