"""Config entry updates should only reconnect when device settings change."""

from types import MappingProxyType
from unittest.mock import MagicMock, patch

import pytest
from homeassistant.const import CONF_HOST, CONF_NAME
from homeassistant.core import HomeAssistant
from homeassistant.helpers.discovery_flow import DiscoveryKey
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.philips_airpurifier_coap import _async_update_listener
from custom_components.philips_airpurifier_coap.config_entry_data import ConfigEntryData
from custom_components.philips_airpurifier_coap.const import CONF_DEVICE_ID, CONF_MODEL, CONF_STATUS, DOMAIN
from custom_components.philips_airpurifier_coap.model import DeviceInformation

ENTRY_DATA = {
    CONF_HOST: "10.0.0.10",
    CONF_MODEL: "AC3829",
    CONF_NAME: "Living room",
    CONF_DEVICE_ID: "test-purifier",
}
RELOAD = "homeassistant.config_entries.ConfigEntries.async_reload"


@pytest.fixture
def configured_entry(hass: HomeAssistant) -> MockConfigEntry:
    """Register a loaded device's connection information and update listener."""
    entry = MockConfigEntry(domain=DOMAIN, data=ENTRY_DATA)
    entry.add_to_hass(hass)
    hass.data[DOMAIN] = {
        entry.entry_id: ConfigEntryData(
            device_information=DeviceInformation(
                host=ENTRY_DATA[CONF_HOST],
                model=ENTRY_DATA[CONF_MODEL],
                name=ENTRY_DATA[CONF_NAME],
                device_id=ENTRY_DATA[CONF_DEVICE_ID],
            ),
            client=MagicMock(),
            coordinator=MagicMock(),
        )
    }
    entry.add_update_listener(_async_update_listener)
    return entry


@pytest.mark.parametrize(
    "updates",
    [
        {"discovery_keys": MappingProxyType({"dhcp": (DiscoveryKey(domain="dhcp", key="test-discovery", version=1),)})},
        {"title": "Renamed entry"},
        {"data": {**ENTRY_DATA, CONF_STATUS: {"pwr": "1"}}},
    ],
    ids=["dhcp-rediscovery", "entry-title", "cached-status"],
)
async def test_metadata_update_preserves_connection(
    hass: HomeAssistant, configured_entry: MockConfigEntry, updates: dict
) -> None:
    """Rediscovery or metadata changes must not interrupt a working observer."""
    with patch(RELOAD, return_value=True) as reload_entry:
        hass.config_entries.async_update_entry(configured_entry, **updates)
        await hass.async_block_till_done()

    reload_entry.assert_not_awaited()


@pytest.mark.parametrize(
    ("key", "value"),
    [
        (CONF_HOST, "10.0.0.20"),
        (CONF_MODEL, "AC2729"),
        (CONF_NAME, "Bedroom"),
        (CONF_DEVICE_ID, "replacement-purifier"),
    ],
)
async def test_device_setting_update_reloads_connection(
    hass: HomeAssistant, configured_entry: MockConfigEntry, key: str, value: str
) -> None:
    """Changing the configured device must still rebuild its connection."""
    with patch(RELOAD, return_value=True) as reload_entry:
        hass.config_entries.async_update_entry(configured_entry, data={**ENTRY_DATA, key: value})
        await hass.async_block_till_done()

    reload_entry.assert_awaited_once_with(configured_entry.entry_id)


async def test_host_option_update_reloads_connection(hass: HomeAssistant, configured_entry: MockConfigEntry) -> None:
    """A new host from the options flow takes effect immediately."""
    with patch(RELOAD, return_value=True) as reload_entry:
        hass.config_entries.async_update_entry(configured_entry, options={CONF_HOST: "10.0.0.20"})
        await hass.async_block_till_done()

    reload_entry.assert_awaited_once_with(configured_entry.entry_id)


async def test_unchanged_effective_host_preserves_connection(
    hass: HomeAssistant, configured_entry: MockConfigEntry
) -> None:
    """Storing an override for the already connected host needs no reconnect."""
    with patch(RELOAD, return_value=True) as reload_entry:
        hass.config_entries.async_update_entry(configured_entry, options={CONF_HOST: ENTRY_DATA[CONF_HOST]})
        await hass.async_block_till_done()

    reload_entry.assert_not_awaited()


async def test_removing_host_override_reloads_connection(
    hass: HomeAssistant, configured_entry: MockConfigEntry
) -> None:
    """Removing an override reconnects to the host stored in entry data."""
    with patch(RELOAD, return_value=True) as reload_entry:
        hass.config_entries.async_update_entry(configured_entry, options={CONF_HOST: "10.0.0.20"})
        await hass.async_block_till_done()
        hass.data[DOMAIN][configured_entry.entry_id].device_information.host = "10.0.0.20"
        reload_entry.reset_mock()

        hass.config_entries.async_update_entry(configured_entry, options={})
        await hass.async_block_till_done()

    reload_entry.assert_awaited_once_with(configured_entry.entry_id)


async def test_missing_runtime_data_still_reloads(hass: HomeAssistant, configured_entry: MockConfigEntry) -> None:
    """Without a live connection snapshot, keep the existing reload behavior."""
    hass.data[DOMAIN].pop(configured_entry.entry_id)

    with patch(RELOAD, return_value=True) as reload_entry:
        hass.config_entries.async_update_entry(configured_entry, title="Renamed entry")
        await hass.async_block_till_done()

    reload_entry.assert_awaited_once_with(configured_entry.entry_id)
