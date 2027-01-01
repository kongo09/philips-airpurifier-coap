"""Shared fixtures for Philips AirPurifier CoAP tests."""

import asyncio
from collections.abc import AsyncGenerator, Coroutine, Generator
from typing import Any
from unittest.mock import AsyncMock, MagicMock, PropertyMock, patch

import pytest
from aioairctrl import CoAPClient
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity import Entity

from custom_components import philips_airpurifier_coap as integration

from .simulated_device import SimulatedNetwork


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    """Enable custom integrations for all tests."""
    yield


@pytest.fixture
def network(hass: HomeAssistant) -> Generator[SimulatedNetwork]:
    """Replace the network. It is empty until a test puts devices into it."""
    # The web server and the frontend are not needed
    hass.config.components.update({"http", "frontend"})
    hass.http = MagicMock(async_register_static_paths=AsyncMock())

    simulated = SimulatedNetwork()
    with (
        patch.object(CoAPClient, "create", simulated.connect),
        patch.object(integration, "add_extra_js_url"),
        patch.object(integration, "get_mac_address", return_value=None),
    ):
        yield simulated


@pytest.fixture
def all_entities() -> Generator[None]:
    """Also enable the entities that are disabled by default."""
    with patch.object(Entity, "entity_registry_enabled_default", new_callable=PropertyMock, return_value=True):
        yield


class Clock:
    """Lets time pass without waiting for it."""

    def __init__(self, loop: asyncio.AbstractEventLoop) -> None:
        """Take over the clock of the event loop, which all timers and timeouts use."""
        self._ahead = 0
        self._threads: set[asyncio.Future] = set()
        real_time, real_run_in_executor = loop.time, loop.run_in_executor

        def run_in_executor(*args: Any) -> asyncio.Future:
            future = real_run_in_executor(*args)
            self._threads.add(future)
            future.add_done_callback(self._threads.discard)
            return future

        loop.time = lambda: real_time() + self._ahead
        loop.run_in_executor = run_in_executor

    async def _settle(self) -> None:
        for _ in range(10):
            await asyncio.sleep(0)
            # Threads run in real time, so wait for them
            if self._threads:
                await asyncio.wait(set(self._threads))

    async def forward(self, seconds: int) -> None:
        """Let some time pass."""
        for _ in range(seconds):
            self._ahead += 1
            await self._settle()

    async def run[T](self, action: Coroutine[Any, Any, T], limit: int = 300) -> T:
        """Return the result of an action, and let time pass until it is there."""
        task = asyncio.ensure_future(action)
        for _ in range(limit):
            await self._settle()
            if task.done():
                return task.result()
            self._ahead += 1
        task.cancel()
        pytest.fail(f"Still not finished after {limit} seconds")


@pytest.fixture
async def clock() -> AsyncGenerator[Clock]:
    """Control the time."""
    loop = asyncio.get_running_loop()
    yield Clock(loop)
    del loop.time, loop.run_in_executor
