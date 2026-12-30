"""Tests for reconnecting and for the status updates of the Coordinator."""

import asyncio
import logging
from collections.abc import AsyncIterator, Iterator
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from custom_components.philips_airpurifier_coap import coordinator as module
from custom_components.philips_airpurifier_coap.coordinator import CONNECT_ATTEMPTS, Coordinator

HOST = "10.0.0.1"


@pytest.fixture(autouse=True)
def _no_waiting() -> Iterator[None]:
    """Retry without waiting."""
    with (
        patch.object(module, "CONNECT_TIMEOUT", 0.01),
        patch.object(module, "CONNECT_RETRY_DELAY", 0),
        patch.object(module, "OBSERVE_RETRY_DELAY", 0),
    ):
        yield


def _make_client(*streams: list[dict | Exception]) -> MagicMock:
    """Build a client. Each observation sends one stream, the last one stays open."""
    remaining = list(streams)

    async def observe_status() -> AsyncIterator[dict]:
        for item in remaining.pop(0) if remaining else []:
            if isinstance(item, Exception):
                raise item
            yield item
        if not remaining:
            await asyncio.Event().wait()

    client = MagicMock()
    client.shutdown = AsyncMock()
    client.observe_status = MagicMock(side_effect=observe_status)
    return client


async def _wait_for(condition) -> None:
    async with asyncio.timeout(1):
        while not condition():
            await asyncio.sleep(0)


async def _never_answer(host: str) -> None:
    await asyncio.Event().wait()


async def test_reconnect_replaces_the_connection() -> None:
    """The old connection is closed only when the new one is there."""
    old_client = _make_client([{"n": 1}])
    new_client = _make_client([{"n": 2}])
    coordinator = Coordinator(MagicMock(), old_client, HOST, None)
    coordinator.async_add_listener(MagicMock())
    await _wait_for(lambda: coordinator.status == {"n": 1})

    async def create(host: str) -> MagicMock:
        old_client.shutdown.assert_not_awaited()
        return new_client

    with patch.object(module.CoAPClient, "create", create):
        await coordinator._reconnect()

    assert coordinator.client is new_client
    old_client.shutdown.assert_awaited_once()
    await _wait_for(lambda: coordinator.status == {"n": 2})

    await coordinator.shutdown()
    new_client.shutdown.assert_awaited_once()


async def test_reconnect_tries_again_without_an_answer() -> None:
    """An attempt that gets no answer must not block the reconnect."""
    new_client = _make_client()
    coordinator = Coordinator(MagicMock(), _make_client(), HOST, None)
    attempts = 0

    async def create(host: str) -> MagicMock:
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            await _never_answer(host)
        return new_client

    with patch.object(module.CoAPClient, "create", create):
        await coordinator._reconnect()

    assert attempts == 2
    assert coordinator.client is new_client
    await coordinator.shutdown()


async def test_failed_reconnect_closes_the_connection(caplog: pytest.LogCaptureFixture) -> None:
    """If the device does not answer, commands must fail at once and one warning is logged."""
    client = _make_client([{"n": 1}])
    coordinator = Coordinator(MagicMock(), client, HOST, None)
    coordinator.async_add_listener(MagicMock())

    with patch.object(module.CoAPClient, "create", side_effect=_never_answer) as create:
        await coordinator._reconnect()
        await coordinator._reconnect()

    assert create.call_count == 2 * CONNECT_ATTEMPTS
    assert coordinator.client is None
    assert coordinator._task is None
    client.shutdown.assert_awaited_once()
    assert len([r for r in caplog.records if r.levelno >= logging.WARNING]) == 1

    await coordinator.shutdown()


async def test_status_updates_start_again_after_an_error(caplog: pytest.LogCaptureFixture) -> None:
    """A status that cannot be decoded must not end the updates."""
    client = _make_client([{"n": 1}, ValueError("broken status")], [ValueError("broken status")], [{"n": 2}])
    coordinator = Coordinator(MagicMock(), client, HOST, None)
    listener = MagicMock()
    coordinator.async_add_listener(listener)

    await _wait_for(lambda: coordinator.status == {"n": 2})

    assert listener.call_count == 2
    assert len([r for r in caplog.records if r.levelno >= logging.WARNING]) == 1
    await coordinator.shutdown()


async def test_shutdown_ends_the_status_updates() -> None:
    """Nothing must keep running when the entry is unloaded."""
    coordinator = Coordinator(MagicMock(), _make_client([{"n": 1}]), HOST, None)
    coordinator.async_add_listener(MagicMock())
    task = coordinator._task
    await _wait_for(lambda: coordinator.status == {"n": 1})

    await coordinator.shutdown()

    assert task.cancelled()
    assert coordinator._task is None
