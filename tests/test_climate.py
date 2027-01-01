"""Heater platform behaviour for CX3120 and CX5120 using synthetic status."""

from unittest.mock import AsyncMock, Mock, patch

import pytest
from homeassistant.components.climate.const import SWING_OFF, SWING_ON, HVACAction, HVACMode
from homeassistant.const import ATTR_TEMPERATURE
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.philips_airpurifier_coap import climate
from custom_components.philips_airpurifier_coap.config_entry_data import ConfigEntryData
from custom_components.philips_airpurifier_coap.const import DOMAIN, PhilipsApi, PresetMode
from custom_components.philips_airpurifier_coap.model import DeviceInformation


@pytest.fixture
async def make_heaters(hass):
    """Create climate entities via their actual platform setup with a fake CoAP client."""

    async def make(model: str, **fields):
        status = {
            PhilipsApi.DEVICE_ID: "test-heater",
            PhilipsApi.WIFI_VERSION: "test-firmware",
            PhilipsApi.NEW2_MODEL_ID: model,
            "D03102": 1,
            "D0310A": 3,
            "D0310C": 66,
            "D0310E": 22,
            "D0313F": 66,
            "D0320F": 0,
            "D03224": 215,
            **fields,
        }
        client = Mock(set_control_values=AsyncMock(), set_control_value=AsyncMock())
        data = ConfigEntryData(
            DeviceInformation(model, "Test heater", "test-heater", "test.invalid"),
            client,
            Mock(status=status, client=client),
            status,
        )
        entry = MockConfigEntry(domain=DOMAIN, data={})
        hass.data[DOMAIN] = {entry.entry_id: data}

        add_entities = Mock()
        await climate.async_setup_entry(hass, entry, add_entities)
        add_entities.assert_called_once()
        entities, update_before_add = add_entities.call_args.args
        assert update_before_add is False
        return entities, client, status

    with patch("custom_components.philips_airpurifier_coap.philips.PhilipsEntity.async_write_ha_state"):
        yield make


@pytest.mark.parametrize("model", ["CX3120", "CX5120"])
async def test_heater_platform_setup(make_heaters, model):
    """Both heater models expose one climate entity with a live device state."""
    (entity,), _, _ = await make_heaters(model)
    assert isinstance(entity, climate.PhilipsHeater)
    assert entity.is_on is True
    assert entity.hvac_mode == HVACMode.HEAT
    assert entity.preset_mode == PresetMode.LOW
    assert entity.current_temperature == 21.5
    assert entity.swing_mode == SWING_OFF


async def test_non_heater_model_has_no_climate_entities(make_heaters):
    """An air purifier without heater capabilities must not create a climate entity."""
    entities, _, _ = await make_heaters("AC3055")
    assert entities == []


@pytest.mark.parametrize("model", ["CX3120", "CX5120"])
async def test_power_switches_the_device(make_heaters, model):
    """Turning the heater off and on sends the corresponding device power value."""
    (entity,), client, status = await make_heaters(model)
    await entity.async_set_hvac_mode(HVACMode.OFF)
    client.set_control_values.assert_awaited_once_with(data={"D03102": 0})
    assert status["D03102"] == 0
    assert entity.is_on is False
    assert entity.hvac_mode == HVACMode.OFF
    assert entity.hvac_action == HVACAction.OFF

    client.set_control_values.reset_mock()
    await entity.async_turn_on()
    client.set_control_values.assert_awaited_once_with(data={"D03102": 1})
    assert status["D03102"] == 1
    assert entity.is_on is True


@pytest.mark.parametrize(
    ("model", "auto_preset"),
    [("CX3120", PresetMode.AUTO_PLUS), ("CX5120", PresetMode.AUTO)],
)
async def test_auto_mode_uses_model_specific_preset(make_heaters, model, auto_preset):
    """CX3120 uses Auto Plus, while CX5120 provides the ordinary Auto preset."""
    (entity,), client, status = await make_heaters(model)
    await entity.async_set_hvac_mode(HVACMode.AUTO)
    client.set_control_values.assert_awaited_once_with(data={"D03102": 1, "D0310A": 3, "D0310C": 0})
    assert status["D0310C"] == 0
    assert entity.preset_mode == auto_preset
    assert entity.hvac_mode == HVACMode.AUTO


@pytest.mark.parametrize("model", ["CX3120", "CX5120"])
@pytest.mark.parametrize(
    ("mode", "mode_a", "mode_b", "preset"),
    [
        (HVACMode.FAN_ONLY, 1, -127, PresetMode.VENTILATION),
        (HVACMode.HEAT, 3, 66, PresetMode.LOW),
    ],
)
async def test_mode_commands(make_heaters, model, mode, mode_a, mode_b, preset):
    """Fan and heat modes select the correct synthetic device command."""
    (entity,), client, status = await make_heaters(model, D03102=0)
    await entity.async_set_hvac_mode(mode)
    client.set_control_values.assert_awaited_once_with(data={"D03102": 1, "D0310A": mode_a, "D0310C": mode_b})
    assert status["D03102"] == 1
    assert status["D0310A"] == mode_a
    assert status["D0310C"] == mode_b
    assert entity.preset_mode == preset
    assert entity.hvac_mode == mode


@pytest.mark.parametrize(
    ("power", "heating_value", "action"),
    [
        (0, 66, HVACAction.OFF),
        (1, 65, HVACAction.HEATING),
        (1, 66, HVACAction.HEATING),
        (1, 67, HVACAction.HEATING),
        (1, -16, HVACAction.IDLE),
        (1, 0, HVACAction.FAN),
    ],
)
async def test_heating_action(make_heaters, power, heating_value, action):
    """Reported heating action follows power and the device's heating status."""
    (entity,), _, _ = await make_heaters("CX3120", D03102=power, D0313F=heating_value)
    assert entity.hvac_action == action


@pytest.mark.parametrize(("model", "on_value"), [("CX3120", 45), ("CX5120", 17222)])
async def test_swing_mode(make_heaters, model, on_value):
    """Use each heater model's distinct oscillation value."""
    (entity,), client, status = await make_heaters(model)
    await entity.async_set_swing_mode(SWING_ON)
    client.set_control_value.assert_awaited_once_with("D0320F", on_value)
    assert status["D0320F"] == on_value
    assert entity.swing_mode == SWING_ON

    client.set_control_value.reset_mock()
    await entity.async_set_swing_mode(SWING_OFF)
    client.set_control_value.assert_awaited_once_with("D0320F", 0)
    assert entity.swing_mode == SWING_OFF


async def test_temperature_state_and_command(make_heaters):
    """Live temperature prefers the legacy key and falls back to tenths of a degree."""
    (entity,), client, status = await make_heaters("CX3120")
    assert entity.current_temperature == 21.5
    status["temp"] = 24
    assert entity.current_temperature == 24
    status.pop("temp")
    status.pop("D03224")
    assert entity.current_temperature is None

    await entity.async_set_temperature(**{ATTR_TEMPERATURE: 23})
    client.set_control_value.assert_awaited_once_with("D0310E", 23)
    assert status["D0310E"] == 23


async def test_invalid_controls_do_not_send_commands(make_heaters):
    """Unsupported modes and a missing temperature do not issue CoAP commands."""
    (entity,), client, status = await make_heaters("CX3120")
    before = status.copy()
    await entity.async_set_preset_mode("unknown")
    await entity.async_set_swing_mode("unknown")
    await entity.async_set_temperature()
    client.set_control_values.assert_not_awaited()
    client.set_control_value.assert_not_awaited()
    assert status == before
