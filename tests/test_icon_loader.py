"""Tests for serving the icon loader."""

from unittest.mock import AsyncMock, MagicMock, patch

from homeassistant.core import HomeAssistant
from homeassistant.loader import async_get_integration

from custom_components.philips_airpurifier_coap import async_setup
from custom_components.philips_airpurifier_coap.const import DOMAIN, LOADER_URL


async def test_loader_url_contains_version(hass: HomeAssistant) -> None:
    """The loader URL must change with each release, so browsers load the new file."""
    hass.http = MagicMock(async_register_static_paths=AsyncMock())

    with patch("custom_components.philips_airpurifier_coap.add_extra_js_url") as add_url:
        assert await async_setup(hass, {})

    integration = await async_get_integration(hass, DOMAIN)
    assert integration.version
    add_url.assert_called_once_with(hass, f"{LOADER_URL}?v={integration.version}")

    # The file itself is served without the version.
    paths = [
        config.url_path for call in hass.http.async_register_static_paths.call_args_list for config in call.args[0]
    ]
    assert LOADER_URL in paths
