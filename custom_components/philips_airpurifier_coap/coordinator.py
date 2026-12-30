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

from .timer import Timer

_LOGGER = logging.getLogger(__name__)

MISSED_PACKAGE_COUNT = 3

# A device answers a connection attempt within seconds or not at all.
CONNECT_TIMEOUT = 10
CONNECT_ATTEMPTS = 3
CONNECT_RETRY_DELAY = 5

OBSERVE_RETRY_DELAY = 30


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

        self._listeners: list[CALLBACK_TYPE] = []
        self._task: Task | None = None

        self._reconnect_task: Task | None = None
        self._reconnect_failed = False
        self._observe_failed = False
        self._timeout: int = 60

        self._timer_disconnected = Timer(
            timeout=self._timeout * MISSED_PACKAGE_COUNT,
            callback=self.reconnect,
            autostart=True,
        )
        self._timer_disconnected.setAutoRestart(True)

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

        await self._async_stop_observing()

        if self.client is not None:
            # Shutting down a broken aiocoap context can raise, which would
            # propagate out of async_unload_entry and strand the config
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
        """Replace the connection with a new one."""

        # Keep the old connection until the new one is there. If the device does
        # not answer, close it anyway, so that commands fail instead of hanging.
        client = await self._async_connect()
        old_client, self.client = self.client, client
        await self._async_stop_observing()
        if old_client is not None:
            with contextlib.suppress(Exception):
                await old_client.shutdown()

        if client is None:
            if not self._reconnect_failed:
                _LOGGER.warning("Could not reconnect to host %s, will keep trying", self.host)
            self._reconnect_failed = True
            return

        if self._reconnect_failed:
            _LOGGER.info("Reconnected to host %s", self.host)
        self._reconnect_failed = False
        self._start_observing()

    async def _async_connect(self) -> CoAPClient | None:
        """Connect to the device, return None if it does not answer."""

        for attempt in range(1, CONNECT_ATTEMPTS + 1):
            try:
                return await asyncio.wait_for(CoAPClient.create(self.host), CONNECT_TIMEOUT)
            except Exception as ex:
                _LOGGER.debug("Attempt %s to connect to host %s failed: %r", attempt, self.host, ex)
            if attempt < CONNECT_ATTEMPTS:
                await asyncio.sleep(CONNECT_RETRY_DELAY)
        return None

    async def async_first_refresh(self) -> None:
        """Refresh the data for the first time."""

        try:
            self.status, timeout = await self.client.get_status()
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
            # Keep the task, so that shutdown() can wait until it has ended.
            self._task.cancel()

    async def _async_observe_status(self) -> None:
        """Observe the status of the device."""

        while True:
            try:
                async for status in self.client.observe_status():
                    self.status = status
                    self._observe_failed = False
                    self._timer_disconnected.reset()
                    for update_callback in self._listeners:
                        update_callback()
                _LOGGER.debug("Host %s ended the status updates", self.host)
            except Exception as ex:
                # For example a status that cannot be decoded.
                if not self._observe_failed:
                    _LOGGER.warning("Status updates of host %s failed, starting them again: %r", self.host, ex)
                self._observe_failed = True

            await asyncio.sleep(OBSERVE_RETRY_DELAY)

    async def _async_stop_observing(self) -> None:
        """Stop the state observation and wait until it has ended."""

        task, self._task = self._task, None
        if task is not None:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    def _start_observing(self) -> None:
        """Schedule state observation."""

        if self._task:
            self._task.cancel()
            self._task = None

        self._task = asyncio.create_task(self._async_observe_status())
        self._timer_disconnected.reset()
