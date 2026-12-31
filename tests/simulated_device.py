"""A simulated Philips device that takes the place of the CoAP client."""

import asyncio
import json
from collections.abc import AsyncIterator
from copy import deepcopy
from typing import Any


class SimulatedDevice:
    """Reports a status, records the commands it gets and does what they say."""

    def __init__(self, name: str, status: dict[str, Any]) -> None:
        """Start with the given status."""
        self.name = name
        self._first_status = deepcopy(status)
        self._status = deepcopy(status)
        self._observers: list[asyncio.Queue] = []
        self.commands: list[dict[str, Any]] = []

    async def reset(self) -> None:
        """Go back to the first status and forget all commands."""
        self._status = deepcopy(self._first_status)
        self._report()
        await self.settle()
        self.commands.clear()

    async def settle(self) -> None:
        """Wait until somebody observes us and has handled everything we reported."""
        async with asyncio.timeout(5):
            while not self._observers:
                await asyncio.sleep(0)
            for observer in self._observers:
                await observer.join()

    def _report(self) -> None:
        for observer in self._observers:
            observer.put_nowait(deepcopy(self._status))

    # From here on, the interface of aioairctrl.CoAPClient

    async def create(self, host: str) -> "SimulatedDevice":
        """Connect to the device."""
        return self

    async def shutdown(self) -> None:
        """Disconnect from the device."""

    async def get_status(self) -> tuple[dict[str, Any], int]:
        """Return the status and for how many seconds it is valid."""
        return deepcopy(self._status), 60

    async def observe_status(self) -> AsyncIterator[dict[str, Any]]:
        """Return the status now and after every change."""
        observer: asyncio.Queue = asyncio.Queue()
        observer.put_nowait(deepcopy(self._status))
        self._observers.append(observer)
        try:
            while True:
                status = await observer.get()
                yield status
                observer.task_done()
        finally:
            self._observers.remove(observer)

    async def set_control_value(self, key: str, value: Any) -> bool:
        """Change one value."""
        return await self.set_control_values({key: value})

    async def set_control_values(self, data: dict[str, Any]) -> bool:
        """Change several values with one command."""
        # Real commands are sent as JSON, so record exactly what the device would get.
        command = json.loads(json.dumps(data))
        self.commands.append(command)
        self._status.update(command)
        self._report()
        return True
