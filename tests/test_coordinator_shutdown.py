"""Regression tests for closing CoAP only after observation cleanup."""

import asyncio
from unittest.mock import AsyncMock, Mock, patch

import pytest

from custom_components.philips_airpurifier_coap.coordinator import Coordinator


@pytest.mark.parametrize("remove_listener_first", [False, True])
async def test_shutdown_awaits_cancelled_tasks(hass, remove_listener_first):
    """Unloading must drain cancelled tasks before closing their transport."""
    finished = []

    async def pending(name):
        try:
            await asyncio.Event().wait()
        finally:
            finished.append(name)

    async def close():
        assert set(finished) == {"observe", "reconnect"}

    client = Mock(shutdown=AsyncMock(side_effect=close))
    with patch("custom_components.philips_airpurifier_coap.coordinator.Timer"):
        coordinator = Coordinator(hass, client, "192.0.2.1", {})
    listener = Mock()
    coordinator._listeners.append(listener)
    observer = coordinator._task = asyncio.create_task(pending("observe"))
    reconnect = coordinator._reconnect_task = asyncio.create_task(pending("reconnect"))
    await asyncio.sleep(0)
    if remove_listener_first:
        coordinator.async_remove_listener(listener)
    await coordinator.shutdown()
    assert observer.done() and reconnect.done()
    assert coordinator._task is None
    assert coordinator._reconnect_task is None
    client.shutdown.assert_awaited_once()


async def test_reconnect_closes_old_observer_before_transport(hass):
    """A reconnect also waits for the previous observer before replacing the client."""
    finished = asyncio.Event()

    async def observe():
        try:
            await asyncio.Event().wait()
        finally:
            finished.set()

    async def close():
        assert finished.is_set()

    client = Mock(shutdown=AsyncMock(side_effect=close))
    replacement = Mock()
    with patch("custom_components.philips_airpurifier_coap.coordinator.Timer"):
        coordinator = Coordinator(hass, client, "192.0.2.1", {})
    coordinator._task = asyncio.create_task(observe())
    await asyncio.sleep(0)
    with (
        patch(
            "custom_components.philips_airpurifier_coap.coordinator.CoAPClient.create",
            new=AsyncMock(return_value=replacement),
        ),
        patch("custom_components.philips_airpurifier_coap.coordinator.Coordinator._start_observing") as start,
    ):
        await coordinator._reconnect()
    client.shutdown.assert_awaited_once()
    assert coordinator.client is replacement
    start.assert_called_once()
