"""AMF970 humidifier and function using synthetic device data."""

from unittest.mock import AsyncMock, Mock, patch

import pytest
from homeassistant.components.humidifier import HumidifierAction
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.philips_airpurifier_coap import humidifier, select
from custom_components.philips_airpurifier_coap.config_entry_data import ConfigEntryData
from custom_components.philips_airpurifier_coap.const import DOMAIN, PhilipsApi
from custom_components.philips_airpurifier_coap.model import DeviceInformation


@pytest.fixture
async def make_entities(hass):
    """Return a function that builds the entities of a platform through its real setup path."""
    status = {
        PhilipsApi.DEVICE_ID: "test-amf970",
        PhilipsApi.WIFI_VERSION: "test-firmware",
        PhilipsApi.NEW2_MODEL_ID: "AMF970/10",
        "D03102": 1,
        "D0310A": 2,
        "D03125": 45,
        "D03128": 50,
    }
    client = Mock(
        set_control_values=AsyncMock(return_value=True),
        set_control_value=AsyncMock(return_value=True),
    )
    data = ConfigEntryData(
        DeviceInformation("AMF970", "Test purifier", "test-amf970", "192.0.2.1"),
        client,
        Mock(status=status, client=client),
        status,
    )
    entry = MockConfigEntry(domain=DOMAIN, data={})
    hass.data[DOMAIN] = {entry.entry_id: data}

    async def make(platform):
        add_entities = Mock()
        await platform.async_setup_entry(hass, entry, add_entities)
        return add_entities.call_args.args[0], client, status

    with patch("custom_components.philips_airpurifier_coap.philips.PhilipsEntity.async_write_ha_state"):
        yield make


@pytest.mark.parametrize(
    ("power", "function", "is_on", "action"),
    [
        (1, 4, True, HumidifierAction.HUMIDIFYING),
        (1, 2, True, HumidifierAction.IDLE),
        (1, 3, True, HumidifierAction.IDLE),
        (0, 4, False, HumidifierAction.HUMIDIFYING),
    ],
)
async def test_humidifier_state(make_entities, power, function, is_on, action):
    """Power is the power of the device, the action follows the function."""
    (entity,), _, status = await make_entities(humidifier)
    status.update(D03102=power, D0310A=function)
    assert entity.is_on is is_on
    assert entity.action == action
    assert entity.current_humidity == 45
    assert entity.mode is None


async def test_humidifier_switches_the_device(make_entities):
    """On and off switch the device, like for all other models."""
    (entity,), client, _ = await make_entities(humidifier)
    await entity.async_turn_off()
    client.set_control_values.assert_awaited_once_with(data={"D03102": 0})
    client.set_control_values.reset_mock()
    await entity.async_turn_on()
    client.set_control_values.assert_awaited_once_with(data={"D03102": 1})


@pytest.mark.parametrize(("requested", "expected"), [(51, 60), (49, 40), (63, 60), (0, 30), (100, 70)])
async def test_target_matches_sent_value(make_entities, requested, expected):
    """The target humidity goes from 30% to 70% in steps of 10%."""
    (entity,), client, _ = await make_entities(humidifier)
    await entity.async_set_humidity(requested)
    client.set_control_value.assert_awaited_once_with("D03128", expected)
    assert entity.target_humidity == expected


@pytest.mark.parametrize(
    ("option", "value"),
    [("fan", 1), ("circulation", 2), ("heating", 3), ("purification_humidification", 4)],
)
async def test_function(make_entities, option, value):
    """Humidification is selected like the other functions."""
    entities, client, _ = await make_entities(select)
    (entity,) = [entity for entity in entities if entity.kind == "D0310A"]
    await entity.async_select_option(option)
    client.set_control_value.assert_awaited_once_with("D0310A", value)
    assert entity.current_option == option
