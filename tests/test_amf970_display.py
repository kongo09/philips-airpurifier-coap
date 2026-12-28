"""AMF970 display backlight tests using synthetic device data."""

from unittest.mock import AsyncMock, Mock, patch

import pytest
from homeassistant.components.light import EFFECT_OFF, ColorMode
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.philips_airpurifier_coap.config_entry_data import ConfigEntryData
from custom_components.philips_airpurifier_coap.const import DOMAIN, SWITCH_AUTO, PhilipsApi
from custom_components.philips_airpurifier_coap.light import (
    PhilipsAMF970Light,
    PhilipsLight,
    async_setup_entry,
)
from custom_components.philips_airpurifier_coap.model import DeviceInformation


async def make_light(hass, model="AMF970"):
    """Build the platform entity through the real setup path."""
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
    add_entities = Mock()
    await async_setup_entry(hass, entry, add_entities)
    entities = add_entities.call_args.args[0]
    assert len(entities) == 1
    return entities[0], client, status


@pytest.fixture
async def display(hass):
    """Provide an isolated display entity."""
    entity, client, status = await make_light(hass)
    with patch("custom_components.philips_airpurifier_coap.philips.PhilipsEntity.async_write_ha_state"):
        yield entity, client, status


def test_platform_registration(display):
    """Keep the original registry entry without exposing a brightness slider."""
    entity, _, _ = display
    assert isinstance(entity, PhilipsAMF970Light)
    assert entity.unique_id == "AMF970-test-device-d0312d"
    assert entity.kind == "D03105"
    assert entity.supported_color_modes == {ColorMode.ONOFF}
    assert entity.brightness is None
    assert entity.effect_list == [EFFECT_OFF, SWITCH_AUTO]


@pytest.mark.parametrize(
    ("mode", "is_on", "effect"),
    [(0, False, EFFECT_OFF), (123, True, EFFECT_OFF), (101, True, SWITCH_AUTO)],
)
def test_read_back_modes(display, mode, is_on, effect):
    """Read the actual control field rather than the delayed mirror field."""
    entity, _, status = display
    status["D03105"] = mode
    assert entity.available
    assert entity.is_on is is_on
    assert entity.effect == effect


def test_missing_status_is_unavailable(display):
    """Missing or unknown display values must not crash the entity."""
    entity, _, status = display
    del status["D03105"]
    assert not entity.available
    assert not entity.is_on
    assert entity.effect is None
    status["D03105"] = 115
    assert not entity.available


@pytest.mark.parametrize(
    ("kwargs", "target"), [({}, 123), ({"effect": SWITCH_AUTO}, 101), ({"effect": EFFECT_OFF}, 123)]
)
async def test_turn_on(display, kwargs, target):
    """Only confirmed manual and automatic modes are sent."""
    entity, client, status = display
    await entity.async_turn_on(**kwargs)
    client.set_control_value.assert_awaited_once_with("D03105", target)
    assert status["D03105"] == target


async def test_turn_off(display):
    """Turn off only the display, not the purifier."""
    entity, client, status = display
    await entity.async_turn_off()
    client.set_control_value.assert_awaited_once_with("D03105", 0)
    assert status["D03105"] == 0


async def test_failed_command_does_not_change_state(display):
    """Do not show the requested mode if the CoAP command fails."""
    entity, client, status = display
    client.set_control_value.return_value = False
    await entity.async_turn_on()
    assert status["D03105"] == 101
    assert entity.effect == SWITCH_AUTO


async def test_amf870_unchanged(hass):
    """Do not change the existing AMF870 mapping."""
    entity, _, _ = await make_light(hass, "AMF870")
    assert type(entity) is PhilipsLight
    assert entity.kind == "D0312D"
    assert entity.unique_id == "AMF870-test-device-d0312d"
