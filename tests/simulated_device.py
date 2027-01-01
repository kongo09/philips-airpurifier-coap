"""A simulated device and its network, which take the place of `aioairctrl` and the real ones."""

import asyncio
import json
from collections.abc import AsyncIterator
from copy import deepcopy
from enum import Enum
from typing import Any, NoReturn


class Problem(Enum):
    """What can be wrong with a device."""

    UNREACHABLE = "the network reports an error"
    NO_ANSWER = "no connection, and no error either"
    QUIET = "the connection works, but no status arrives"


class SimulatedDevice:
    """Reports a status, records the commands it gets and does what they say."""

    def __init__(self, name: str, status: dict[str, Any]) -> None:
        """Start with the given status."""
        self.name = name
        self._first_status = deepcopy(status)
        self._status = deepcopy(status)
        self._problem: Problem | None = None
        # Like a real device, it only reports to whoever asked last.
        self._observer: asyncio.Queue | None = None
        self.commands: list[dict[str, Any]] = []
        # How often somebody tried to connect, how many still wait, and which connections are open
        self.attempts = 0
        self.waiting = 0
        self.connections: list[SimulatedConnection] = []
        # How many seconds it takes to connect, and how many of the next attempts or commands get no answer
        self.delay = 0
        self.lost_answers = 0
        # What a real device or the library would not forgive
        self.mistakes: list[str] = []

    @property
    def status(self) -> dict[str, Any]:
        """Return a copy of the current status."""
        return deepcopy(self._status)

    async def reset(self) -> None:
        """Go back to the first status and forget all commands."""
        self._status = deepcopy(self._first_status)
        self._report()
        await self.settle()
        self.commands.clear()

    async def settle(self) -> None:
        """Wait until somebody observes us and has handled everything we reported."""
        async with asyncio.timeout(5):
            while self._observer is None:
                await asyncio.sleep(0)
            await self._observer.join()

    def change(self, **values: Any) -> None:
        """Change the status, for example because somebody pressed a button on the device."""
        self._status.update(values)
        self._report()

    def fail(self, problem: Problem) -> None:
        """Have a problem from now on. The device also forgets who observed it."""
        self._problem = problem
        self._observer = None

    def recover(self) -> None:
        """Work normally again."""
        self._problem = None

    def send_garbage(self) -> None:
        """Report something that nobody can read."""
        assert self._observer is not None
        self._observer.put_nowait(ValueError("not a status"))

    def _report(self) -> None:
        if self._observer is not None:
            self._observer.put_nowait(self.status)

    async def _answer(self, *silent_for: Problem) -> None:
        """Return if the device answers. Without an answer, this never ends."""
        if self._problem is Problem.UNREACHABLE:
            raise OSError
        if self._problem in silent_for:
            await _wait_forever()

    async def _lose_answer(self) -> None:
        if self.lost_answers:
            self.lost_answers -= 1
            await _wait_forever()

    async def connect(self) -> "SimulatedConnection":
        """Connect to the device."""
        self.attempts += 1
        self.waiting += 1
        try:
            await self._answer(Problem.NO_ANSWER)
            await self._lose_answer()
            await asyncio.sleep(self.delay)
        finally:
            self.waiting -= 1
        connection = SimulatedConnection(self)
        self.connections.append(connection)
        return connection


class SimulatedConnection:
    """Has the interface of `aioairctrl.CoAPClient`."""

    def __init__(self, device: SimulatedDevice) -> None:
        """Belong to a device."""
        self._device = device
        self._observing = False

    async def shutdown(self) -> None:
        """Disconnect. Like the real one, this fails if it is already disconnected."""
        if self not in self._device.connections:
            raise AttributeError
        if self._observing:
            self._device.mistakes.append("connection closed while it was still used")
        self._device.connections.remove(self)

    async def _request(self) -> None:
        if self not in self._device.connections:
            raise RuntimeError
        await self._device._answer(Problem.NO_ANSWER, Problem.QUIET)

    async def get_status(self) -> tuple[dict[str, Any], int]:
        """Return the status and for how many seconds it is valid."""
        await self._request()
        self._device._observer = None
        return self._device.status, 60

    async def observe_status(self) -> AsyncIterator[dict[str, Any]]:
        """Return the status now and after every change."""
        await self._request()
        observer = self._device._observer = asyncio.Queue()
        self._observing = True
        self._device._report()
        try:
            while True:
                status = await observer.get()
                if self not in self._device.connections:
                    await _wait_forever()
                if isinstance(status, Exception):
                    raise status
                yield status
                observer.task_done()
        finally:
            self._observing = False
            if self._device._observer is observer:
                self._device._observer = None

    async def set_control_value(self, key: str, value: Any) -> bool:
        """Change one value."""
        return await self.set_control_values({key: value})

    async def set_control_values(self, data: dict[str, Any]) -> bool:
        """Change several values with one command."""
        await self._request()
        await self._device._lose_answer()
        # Real commands are sent as JSON, so record exactly what the device would get.
        command = json.loads(json.dumps(data))
        self._device.commands.append(command)
        self._device.change(**command)
        return True


class SimulatedNetwork(dict[str, SimulatedDevice]):
    """The devices by their address."""

    async def connect(self, host: str) -> SimulatedConnection:
        """Connect to the device at this address."""
        if host not in self:
            await _wait_forever()
        return await self[host].connect()


async def _wait_forever() -> NoReturn:
    await asyncio.get_running_loop().create_future()
    raise AssertionError
