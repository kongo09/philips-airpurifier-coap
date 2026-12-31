"""Module containing the Coordinator class to manage data requests from the Philips API."""

import asyncio
import contextlib
import logging
from asyncio.tasks import Task
from collections.abc import Callable
from typing import Any

from aioairctrl import CoAPClient
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryNotReady

from .const import CONF_DEVICE_ID, DOMAIN, PhilipsApi
from .timer import Timer

_LOGGER = logging.getLogger(__name__)

MISSED_PACKAGE_COUNT = 3
# A quiet device reports again after a reconnect, which takes a moment. Leave time for it.
RUNNING_COUNT = MISSED_PACKAGE_COUNT + 1


@callback
def async_running_entry(hass: HomeAssistant, host: str) -> ConfigEntry | None:
    """Find the entry of a device that we know is at this address, without asking the device."""
    for data in hass.data.get(DOMAIN, {}).values():
        if data.coordinator.host == host and data.coordinator.hears_from_device:
            return data.coordinator.entry
    return None


class Coordinator:
    """Class to coordinate the data requests from the Philips API."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        client: CoAPClient,
        host: str,
        status: dict[str, Any] | None,
    ) -> None:
        """Initialize the Coordinator.

        :param hass: HomeAssistant instance.
        :param entry: Config entry of the device.
        :param client: CoAPClient instance.
        :param host: Host address of the device.
        :param status: Initial status of the device.
        """

        self.hass = hass
        self.entry = entry
        self.client = client
        self.host = host
        self.status = status

        self._last_report: float | None = None
        # Another device has the address of ours, so we neither show its values nor control it.
        self.wrong_device = False

        self._listeners: list[CALLBACK_TYPE] = []
        self._task: Task | None = None

        self._reconnect_task: Task | None = None
        self._timeout: int = 60

        self._timer_disconnected = Timer(
            timeout=self._timeout * MISSED_PACKAGE_COUNT,
            callback=self.reconnect,
            autostart=True,
        )
        self._timer_disconnected.setAutoRestart(True)

    @property
    def hears_from_device(self) -> bool:
        """Return True if our device has reported lately, and no other one has taken its address."""
        return (
            not self.wrong_device
            and self._last_report is not None
            and self.hass.loop.time() - self._last_report < self._timeout * RUNNING_COUNT
        )

    def _is_wrong_device(self, status: dict[str, Any]) -> bool:
        """Return True if this is the status of another device. The ID of a device never changes."""
        return status.get(PhilipsApi.DEVICE_ID) not in (None, self.entry.data[CONF_DEVICE_ID])

    @callback
    def _set_wrong_device(self, wrong_device: bool) -> None:
        """Remember if another device has our address, and tell the user once."""
        if wrong_device and not self.wrong_device:
            _LOGGER.warning(
                "Another device answers at %s, the address of %s. Add %s again with its new address",
                self.host,
                self.entry.title,
                self.entry.title,
            )
        self.wrong_device = wrong_device

    @callback
    def _notify_listeners(self) -> None:
        for update_callback in self._listeners:
            update_callback()

    async def shutdown(self):
        """Shutdown the API connection."""

        if self._reconnect_task is not None:
            self._reconnect_task.cancel()

        if self._timer_disconnected is not None:
            # Force the cancel: an unguarded Timer.cancel() raises
            # CallbackRunningException if it lands while the timeout callback
            # is running - which is exactly the case when we unload during a
            # reconnect - and the auto-restarting timer would otherwise keep
            # running after the entry is gone.
            self._timer_disconnected.setAutoRestart(False)
            self._timer_disconnected.cancel(msg="SHUTDOWN", force=True)

        if self.client is not None:
            # The client may already be (partially) shut down, e.g. after a
            # _reconnect() whose CoAPClient.create() timed out. Shutting an
            # aiocoap context down a second time raises AttributeError, which
            # would propagate out of async_unload_entry and strand the config
            # entry in FAILED_UNLOAD - a state that neither a reload nor
            # re-enabling recovers from, only restarting Home Assistant.
            with contextlib.suppress(Exception):
                await self.client.shutdown()
            self.client = None

    async def reconnect(self):
        """Reconnect to the API connection."""

        # A device only reports to whoever asked last, so asking it here would take the
        # updates away from the entry it belongs to.
        if async_running_entry(self.hass, self.host) not in (None, self.entry):
            self._set_wrong_device(True)
            self._notify_listeners()
            return

        try:
            if self._reconnect_task is not None:
                self._reconnect_task.cancel()
                self._reconnect_task = None

            self._reconnect_task = asyncio.create_task(self._reconnect())

        except Exception:
            _LOGGER.exception("Exception on starting reconnect!")

    async def _reconnect(self):
        """Reconnect to the API connection."""

        try:
            with contextlib.suppress(Exception):
                await self.client.shutdown()

            # Drop the reference to the client we just shut down before
            # reconnecting. If create() below fails - which it does whenever
            # the device is still unreachable - self.client must not keep
            # pointing at a dead aiocoap context for shutdown() to trip over.
            self.client = None

            self.client = await CoAPClient.create(self.host)
            self._start_observing()

        except asyncio.CancelledError:
            # Silently drop this exception, because we are responsible for it.
            # Reconnect took to long
            pass

        except Exception:
            _LOGGER.exception("_reconnect error")

    async def async_first_refresh(self) -> None:
        """Refresh the data for the first time."""

        try:
            status, timeout = await asyncio.wait_for(self.client.get_status(), timeout=30)
            self._timeout = timeout
            if self._timer_disconnected is not None:
                self._timer_disconnected.setTimeout(timeout * MISSED_PACKAGE_COUNT)
            _LOGGER.debug("finished first refresh for host %s", self.host)

        except Exception as ex:
            _LOGGER.exception("Config not ready, first refresh failed for host %s", self.host)
            raise ConfigEntryNotReady from ex

        if self._is_wrong_device(status):
            self._set_wrong_device(True)
            raise ConfigEntryNotReady
        self.status = status

    @callback
    def async_add_listener(self, update_callback: CALLBACK_TYPE) -> Callable[[], None]:
        """Listen for data updates."""

        start_observing = not self._listeners
        self._listeners.append(update_callback)

        if start_observing:
            self._start_observing()

        @callback
        def remove_listener() -> None:
            """Remove update listener."""
            self.async_remove_listener(update_callback)

        return remove_listener

    @callback
    def async_remove_listener(self, update_callback) -> None:
        """Remove data update."""

        self._listeners.remove(update_callback)

        if not self._listeners and self._task:
            self._task.cancel()
            self._task = None

    async def _async_observe_status(self) -> None:
        """Observe the status of the device."""

        async for status in self.client.observe_status():
            self._set_wrong_device(self._is_wrong_device(status))
            if self.wrong_device:
                # Stop listening. The timer looks again later if our device is back.
                self._notify_listeners()
                return
            self.status = status
            self._last_report = self.hass.loop.time()
            self._timer_disconnected.reset()
            self._notify_listeners()

    def _start_observing(self) -> None:
        """Schedule state observation."""

        if self._task:
            self._task.cancel()
            self._task = None

        self._task = asyncio.create_task(self._async_observe_status())
        self._timer_disconnected.reset()
