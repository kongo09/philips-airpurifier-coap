"""AMF970 humidification commands using synthetic device data."""

from unittest.mock import AsyncMock, Mock, patch

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.philips_airpurifier_coap.config_entry_data import ConfigEntryData
from custom_components.philips_airpurifier_coap.const import DOMAIN, PhilipsApi
from custom_components.philips_airpurifier_coap.humidifier import (
    PhilipsAMF970Humidifier,
    async_setup_entry,
)
from custom_components.philips_airpurifier_coap.model import DeviceInformation


@pytest.fixture
async def humidifier(hass):
    """Create the entity through the platform, with no network or private device data."""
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
    add_entities = Mock()
    await async_setup_entry(hass, entry, add_entities)
    entities = add_entities.call_args.args[0]
    assert len(entities) == 1
    entity = entities[0]
    assert isinstance(entity, PhilipsAMF970Humidifier)
    with patch("custom_components.philips_airpurifier_coap.philips.PhilipsEntity.async_write_ha_state"):
        yield entity, client, status


@pytest.mark.parametrize("power,mode,expected", [(1, 4, True), (0, 4, False), (1, 3, False)])
async def test_humidifier_state(humidifier, power, mode, expected):
    """Power alone does not mean humidification is enabled."""
    entity, _, status = humidifier
    status.update(D03102=power, D0310A=mode)
    assert entity.is_on is expected
    assert entity.action is None
    assert entity.current_humidity == 45


async def test_turn_on(humidifier):
    """Starting humidification selects the correct function as well as power."""
    entity, client, status = humidifier
    status["D03102"] = 0
    await entity.async_turn_on()
    client.set_control_values.assert_awaited_once_with(data={"D03102": 1, "D0310A": 4})
    assert entity.is_on


@pytest.mark.parametrize("power,mode", [(1, 1), (1, 2), (1, 3), (0, 4)])
async def test_turn_off_does_not_interrupt_other_functions(humidifier, power, mode):
    """Turning off an inactive humidifier must not stop heating or fan operation."""
    entity, client, status = humidifier
    status.update(D03102=power, D0310A=mode)
    await entity.async_turn_off()
    client.set_control_values.assert_not_awaited()


async def test_turn_off_returns_to_circulation(humidifier):
    """Stop humidification while keeping the purifier powered."""
    entity, client, status = humidifier
    status["D0310A"] = 4
    await entity.async_turn_off()
    client.set_control_values.assert_awaited_once_with(data={"D0310A": 2})
    assert status["D03102"] == 1
    assert not entity.is_on


@pytest.mark.parametrize("requested,expected", [(51, 60), (49, 40), (63, 60), (0, 40), (100, 70)])
async def test_target_matches_sent_value(humidifier, requested, expected):
    """Report the actual quantized command, including the HA increment buttons."""
    entity, client, _ = humidifier
    await entity.async_set_humidity(requested)
    client.set_control_value.assert_awaited_once_with("D03128", expected)
    assert entity.target_humidity == expected


async def test_failed_commands_do_not_change_state(humidifier):
    """Rejected commands must not be reported as successful state changes."""
    entity, client, status = humidifier
    original = status.copy()
    client.set_control_values.return_value = False
    client.set_control_value.return_value = False
    await entity.async_turn_on()
    await entity.async_set_humidity(60)
    assert status == original
    status["D0310A"] = 4
    await entity.async_turn_off()
    assert entity.is_on
