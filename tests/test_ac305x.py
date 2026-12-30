"""AC3055 and AC3059: child lock and allergy sleep, both described in their shared manual."""

from unittest.mock import AsyncMock, Mock

import pytest

from custom_components.philips_airpurifier_coap import fan, switch
from custom_components.philips_airpurifier_coap.config_entry_data import ConfigEntryData
from custom_components.philips_airpurifier_coap.const import DOMAIN
from custom_components.philips_airpurifier_coap.model import DeviceInformation

# From the status of an AC3055/50, see #31
STATUS = {"DeviceId": "test", "WifiVersion": "test", "pwr": "1", "cl": False, "mode": "AG", "om": "s"}


async def _entity(platform, model: str, **fields):
    """Return the first entity of a platform, and the client it sends commands to."""
    status = {**STATUS, **fields}
    client = Mock(set_control_value=AsyncMock(), set_control_values=AsyncMock())
    data = ConfigEntryData(
        DeviceInformation(model, "Test", "test", "test.invalid"), client, Mock(status=status, client=client), status
    )
    add_entities = Mock()
    await platform.async_setup_entry(Mock(data={DOMAIN: {"test": data}}), Mock(entry_id="test"), add_entities)
    entity = add_entities.call_args.args[0][0]
    entity.async_write_ha_state = Mock()
    return entity, client


@pytest.mark.parametrize("model", ["AC3055", "AC3059"])
async def test_child_lock(model: str) -> None:
    """The child lock can be read and switched."""
    entity, client = await _entity(switch, model)
    assert entity.is_on is False
    await entity.async_turn_on()
    client.set_control_value.assert_awaited_once_with("cl", True)
    assert entity.is_on is True


@pytest.mark.parametrize("model", ["AC3055", "AC3059"])
async def test_allergy_sleep(model: str) -> None:
    """Allergy sleep can be selected and is recognized."""
    entity, client = await _entity(fan, model)
    assert entity.preset_modes == ["auto", "sleep", "sleep_allergy", "speed_1", "speed_2", "turbo"]
    assert entity.preset_mode == "auto"
    await entity.async_set_preset_mode("sleep_allergy")
    client.set_control_values.assert_awaited_once_with(data={"pwr": "1", "mode": "AS", "om": "as"})

    entity, _ = await _entity(fan, model, mode="AS", om="as")
    assert entity.preset_mode == "sleep_allergy"
