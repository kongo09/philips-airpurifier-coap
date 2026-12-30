"""AMF970 display backlight and switches using synthetic device data."""

from unittest.mock import AsyncMock, Mock, patch

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.philips_airpurifier_coap import light, select, switch
from custom_components.philips_airpurifier_coap.config_entry_data import ConfigEntryData
from custom_components.philips_airpurifier_coap.const import DOMAIN, PhilipsApi
from custom_components.philips_airpurifier_coap.model import DeviceInformation


async def make_entities(hass, platform, model="AMF970"):
    """Build the entities of a platform through its real setup path."""
    status = {
        PhilipsApi.DEVICE_ID: "test-device",
        PhilipsApi.WIFI_VERSION: "test-firmware",
        PhilipsApi.NEW2_MODEL_ID: f"{model}/10",
        "D03104": 101,
        "D03105": 101,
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
    add_entities = Mock()
    await platform.async_setup_entry(hass, entry, add_entities)
    return add_entities.call_args.args[0], client, status


@pytest.fixture
async def display(hass):
    """Provide the display backlight select."""
    entities, client, status = await make_entities(hass, select)
    displays = [entity for entity in entities if entity.kind == "D03105"]
    assert len(displays) == 1
    with patch("custom_components.philips_airpurifier_coap.philips.PhilipsEntity.async_write_ha_state"):
        yield displays[0], client, status


@pytest.mark.parametrize(("mode", "option"), [(0, "off"), (123, "bright"), (101, "auto")])
def test_read_back_modes(display, mode, option):
    """Read the actual control field, not the delayed mirror."""
    entity, _, status = display
    status["D03105"] = mode
    assert entity.state == option


def test_unknown_mode(display):
    """Missing or unknown display values must not crash the entity."""
    entity, _, status = display
    status["D03105"] = 115
    assert entity.state is None
    del status["D03105"]
    assert entity.state is None


@pytest.mark.parametrize(("option", "target"), [("off", 0), ("bright", 123), ("auto", 101)])
async def test_select_option(display, option, target):
    """Only confirmed modes are sent and only the display field is changed."""
    entity, client, status = display
    await entity.async_select_option(option)
    client.set_control_value.assert_awaited_once_with("D03105", target)
    assert status["D03105"] == target
    assert status["D03104"] == 101


@pytest.mark.parametrize(
    ("model", "lights", "child_lock"),
    [("AMF765", ["D0312D"], True), ("AMF870", ["D0312D"], True), ("AMF970", [], False)],
)
async def test_only_reported_controls(hass, model, lights, child_lock):
    """The AMF970 reports neither a child lock nor the display value of its siblings."""
    entities, _, _ = await make_entities(hass, light, model)
    assert [entity.kind for entity in entities] == lights
    entities, _, _ = await make_entities(hass, switch, model)
    assert ("D03103" in [entity.kind for entity in entities]) is child_lock
