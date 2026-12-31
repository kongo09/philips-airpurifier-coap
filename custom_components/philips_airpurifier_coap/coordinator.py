"""Module containing the Coordinator class to manage data requests from the Philips API."""

import asyncio
import contextlib
import logging
from asyncio.tasks import Task
from collections.abc import Callable
from typing import Any

from aioairctrl import CoAPClient
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryNotReady

from .const import PhilipsApi
from .timer import Timer

_LOGGER = logging.getLogger(__name__)

MISSED_PACKAGE_COUNT = 3


class Coordinator:
    """Class to coordinate the data requests from the Philips API."""

    def __init__(self, hass: HomeAssistant, client: CoAPClient, host: str, status: dict[str, Any] | None) -> None:
        """Initialize the Coordinator.

        :param hass: HomeAssistant instance.
        :param client: CoAPClient instance.
        :param host: Host address of the device.
        :param status: Initial status of the device.
        """

        self.hass = hass
        self.client = client
        self.host = host
        self.status = status

        self._last_report: float | None = None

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

    def hears_from(self, device_id: str) -> bool:
        """Return True if this device has reported lately, and no other one has taken its address."""
        return (
            self._last_report is not None
            and self.hass.loop.time() - self._last_report < self._timeout * MISSED_PACKAGE_COUNT
            and self.status is not None
            and self.status.get(PhilipsApi.DEVICE_ID) == device_id
        )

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
            self.status, timeout = await asyncio.wait_for(self.client.get_status(), timeout=30)
            self._timeout = timeout
            if self._timer_disconnected is not None:
                self._timer_disconnected.setTimeout(timeout * MISSED_PACKAGE_COUNT)
            _LOGGER.debug("finished first refresh for host %s", self.host)

        except Exception as ex:
            _LOGGER.exception("Config not ready, first refresh failed for host %s", self.host)
            raise ConfigEntryNotReady from ex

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
            self.status = status
            self._last_report = self.hass.loop.time()
            self._timer_disconnected.reset()
            for update_callback in self._listeners:
                update_callback()

    def _start_observing(self) -> None:
        """Schedule state observation."""

        if self._task:
            self._task.cancel()
            self._task = None

        self._task = asyncio.create_task(self._async_observe_status())
        self._timer_disconnected.reset()
