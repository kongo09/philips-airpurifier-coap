"""Tests for adding, starting, losing and removing a device.

Like in `test_devices.py`, the tests only look at the two ends: what Home Assistant shows, and what
the simulated device notices. They check the result and not how or when exactly we try again. So
they say "the values are right again within five minutes", but not how many attempts that takes.
"""

import asyncio
import json
import logging
import re
from pathlib import Path
from typing import Any

import pytest
from homeassistant.config_entries import SOURCE_DHCP, SOURCE_USER, ConfigEntry, ConfigEntryState
from homeassistant.const import CONF_HOST, EVENT_STATE_CHANGED
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.service_info.dhcp import DhcpServiceInfo
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components import philips_airpurifier_coap as integration

from .conftest import Clock
from .simulated_device import Problem, SimulatedDevice, SimulatedNetwork

DOMAIN = "philips_airpurifier_coap"
DEVICES = Path(__file__).parent / "devices"
TEXTS = json.loads((Path(integration.__file__).parent / "strings.json").read_text(encoding="utf-8"))["config"]
SENSOR = "sensor.test_device_pm2_5"
HOST = "192.0.2.1"
OTHER_HOST = "192.0.2.2"

MINUTE = 60
# A device that works again must show the right values after this time
BACK_AGAIN = 5 * MINUTE

ALL_PROBLEMS = pytest.mark.parametrize("problem", Problem, ids=lambda problem: problem.name.lower())
WRONG_ADDRESSES = pytest.mark.parametrize(
    "host", ["", "not an address", "192.16", "192.168.1", "192.168.1.300", "1234", "purifier..local"]
)


class Home:
    """What a user does with Home Assistant."""

    def __init__(self, hass: HomeAssistant, clock: Clock) -> None:
        """Start without any device."""
        self.hass = hass
        self.clock = clock

    async def add(self, host: str = HOST) -> dict[str, Any]:
        """Add a device by its address."""
        flow = await self.hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
        return await self.enter(flow, host)

    async def add_other(self, network: SimulatedNetwork, host: str) -> SimulatedDevice:
        """Add a second device of another model."""
        network[host] = make_device("AC2889", DeviceId="second", name="Second")
        assert (await self.add(host))["type"] == FlowResultType.CREATE_ENTRY
        return network[host]

    async def discover(self, host: str = HOST) -> dict[str, Any]:
        """Let the router tell us about a device."""
        info = DhcpServiceInfo(ip=host, hostname="mxchip", macaddress="b0f893000001")
        return await self.clock.run(
            self.hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_DHCP}, data=info)
        )

    async def change_address(self, host: str) -> dict[str, Any]:
        """Enter another address in the options."""
        flow = await self.hass.config_entries.options.async_init(self.entry.entry_id)
        return await self.enter(flow, host)

    async def enter(self, dialog: dict[str, Any], host: str) -> dict[str, Any]:
        """Enter an address in a dialog that is open."""
        entries = self.hass.config_entries
        flows = entries.flow if dialog["handler"] == DOMAIN else entries.options
        return await self.clock.run(flows.async_configure(dialog["flow_id"], {CONF_HOST: host}))

    async def start(self, **entry: Any) -> None:
        """Start Home Assistant with a device that was added earlier."""
        MockConfigEntry(domain=DOMAIN, **entry).add_to_hass(self.hass)
        await self.clock.run(self.hass.config_entries.async_setup(self.entry.entry_id))

    async def unload(self) -> None:
        """Disable the device."""
        assert await self.clock.run(self.hass.config_entries.async_unload(self.entry.entry_id))

    @property
    def entry(self) -> ConfigEntry:
        """Return the only device."""
        (entry,) = self.hass.config_entries.async_entries(DOMAIN)
        return entry

    async def follows(self, device: SimulatedDevice, within: int = 1) -> bool:
        """Tell if Home Assistant shows a new value of the device in time."""
        device.value = getattr(device, "value", 100) + 1
        device.change(pm25=device.value)
        for _ in range(within):
            await self.clock.forward(1)
            state = self.hass.states.get(SENSOR)
            if state and state.state == str(device.value):
                return True
        return False


@pytest.fixture
def device(network: SimulatedNetwork) -> SimulatedDevice:
    """Put a device into the network."""
    network[HOST] = make_device()
    return network[HOST]


@pytest.fixture
async def home(hass: HomeAssistant, network: SimulatedNetwork, clock: Clock):
    """Provide a Home Assistant without any device, and stop it at the end."""
    home = Home(hass, clock)
    yield home
    for entry in hass.config_entries.async_entries(DOMAIN):
        await clock.run(hass.config_entries.async_remove(entry.entry_id))
    assert not [mistake for device in network.values() for mistake in device.mistakes]


@pytest.fixture
async def added(home: Home, device: SimulatedDevice) -> SimulatedDevice:
    """Provide a device that was added and works."""
    await home.add()
    assert await home.follows(device)
    return device


def make_device(name: str = "AC2729", /, **status: Any) -> SimulatedDevice:
    """Return a device with the status of a real one."""
    return SimulatedDevice(name, json.loads((DEVICES / f"{name}.json").read_text(encoding="utf-8")) | status)


def record(home: Home, entity: str = SENSOR) -> list[str]:
    """Return a list that gets every state that Home Assistant shows from now on."""
    states = []

    @callback
    def add(event: Event) -> None:
        if event.data["entity_id"] == entity and event.data["new_state"]:
            states.append(event.data["new_state"].state)

    home.hass.bus.async_listen(EVENT_STATE_CHANGED, add)
    return states


def warnings(caplog: pytest.LogCaptureFixture) -> list[str]:
    """Return our warnings and errors in the log."""
    return [r.getMessage() for r in caplog.records if r.levelno >= logging.WARNING and DOMAIN in r.name]


def message(result: dict[str, Any]) -> str:
    """Return what the user reads when a dialog has ended."""
    group, key = ("abort", result["reason"]) if "reason" in result else ("create_entry", result["description"])
    return TEXTS[group][key].format(**result["description_placeholders"]) if key else ""


# Adding a device


async def test_add(home: Home, device: SimulatedDevice) -> None:
    """A device is added by its address, and one connection stays open."""
    result = await home.add()

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert home.entry.title == "AC2729/10 Test device"
    assert home.entry.state is ConfigEntryState.LOADED
    assert await home.follows(device)
    assert len(device.connections) == 1


async def test_add_discovered(home: Home, device: SimulatedDevice) -> None:
    """A discovered device is added after the user has confirmed it."""
    result = await home.discover()
    assert result["type"] is FlowResultType.FORM
    assert not home.hass.config_entries.async_entries(DOMAIN)

    await home.clock.run(home.hass.config_entries.flow.async_configure(result["flow_id"], {}))
    assert await home.follows(device)
    assert len(device.connections) == 1


@ALL_PROBLEMS
async def test_add_with_problem(home: Home, device: SimulatedDevice, problem: Problem) -> None:
    """The user is told about a problem, and can try again in the same dialog."""
    device.fail(problem)

    result = await home.add()

    assert result["errors"]
    assert result["data_schema"]({}) == {CONF_HOST: HOST}  # still filled in
    assert not home.hass.config_entries.async_entries(DOMAIN)
    assert not device.connections

    device.recover()
    result = await home.enter(result, HOST)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert await home.follows(device)


@ALL_PROBLEMS
async def test_discover_with_problem(home: Home, device: SimulatedDevice, problem: Problem) -> None:
    """A discovered device that sends no status is not offered, and no connection stays open."""
    device.fail(problem)

    try:
        result = await home.discover()
    except Exception:
        assert problem is Problem.UNREACHABLE  # nobody is waiting for the result
    else:
        assert result["type"] is FlowResultType.ABORT
    assert not home.hass.config_entries.async_entries(DOMAIN)
    assert not device.connections


@pytest.mark.parametrize("way", ["add", "discover"])
async def test_add_unsupported_model(home: Home, network: SimulatedNetwork, way: str) -> None:
    """A model we don't know is refused."""
    network[HOST] = device = make_device(modelid="AC9999/10")

    result = await getattr(home, way)()

    assert (result["type"], result["reason"]) == (FlowResultType.ABORT, "model_unsupported")
    assert not device.connections


@WRONG_ADDRESSES
async def test_add_wrong_address(home: Home, network: SimulatedNetwork, host: str) -> None:
    """Something that can't be an address is refused at once, and can be corrected."""
    network[HOST] = make_device()

    result = await home.add(host)
    assert result["errors"] == {CONF_HOST: "host"}

    result = await home.enter(result, HOST)
    assert result["type"] is FlowResultType.CREATE_ENTRY


@pytest.mark.parametrize("host", ["purifier", "purifier2.fritz.box", "mxchip-1", "192.0.2.1", "2001:db8::1"])
async def test_add_address(home: Home, network: SimulatedNetwork, host: str) -> None:
    """Hostnames and complete IP addresses are fine."""
    device = network[host] = make_device()
    await home.add(host)
    assert await home.follows(device)


@pytest.mark.parametrize("way", ["add", "discover"])
async def test_add_again(home: Home, added: SimulatedDevice, way: str) -> None:
    """Adding the same device twice changes nothing, and the device keeps working."""
    attempts = added.attempts
    result = await getattr(home, way)()

    assert message(result) == "AC2729/10 Test device is already set up at this address."
    assert await home.follows(added)
    assert added.attempts == attempts


async def test_add_again_with_problem(home: Home, added: SimulatedDevice) -> None:
    """If a device is gone, adding it again must not claim that it is still there."""
    added.fail(Problem.NO_ANSWER)
    await home.clock.forward(BACK_AGAIN)

    result = await home.add()

    assert (result["type"], result["errors"]) == (FlowResultType.FORM, {CONF_HOST: "timeout"})


@pytest.mark.parametrize("way", ["add", "discover"])
async def test_add_again_with_new_address(
    home: Home, network: SimulatedNetwork, added: SimulatedDevice, way: str
) -> None:
    """If a device has a new address, adding it again is enough."""
    network[OTHER_HOST] = network.pop(HOST)

    result = await getattr(home, way)(OTHER_HOST)

    assert message(result) == (
        "AC2729/10 Test device is already set up. Its address was changed from 192.0.2.1 to 192.0.2.2."
    )
    assert await home.follows(added, within=MINUTE)
    assert len(added.connections) == 1


HINT = (
    "This address used to belong to AC2729/10 Test device. "
    "Add AC2729/10 Test device again with its new address, or delete it if you no longer use it."
)


async def test_add_at_address_of_other_device(home: Home, network: SimulatedNetwork, added: SimulatedDevice) -> None:
    """A new device can get the address of one that has moved. The user learns what to do."""
    network[OTHER_HOST] = network.pop(HOST)
    network[HOST] = make_device("AC2889", DeviceId="second", name="Second")
    await home.clock.forward(BACK_AGAIN)

    result = await home.add()
    assert result["type"] == FlowResultType.CREATE_ENTRY
    assert message(result) == HINT

    result = await home.add(OTHER_HOST)
    assert message(result).startswith("AC2729/10 Test device is already set up. Its address was changed")
    assert await home.follows(added, within=MINUTE)


async def test_add_after_swapped_addresses(home: Home, network: SimulatedNetwork, added: SimulatedDevice) -> None:
    """If two devices have swapped their addresses, adding both again is enough."""
    network[OTHER_HOST] = make_device("AC2889", DeviceId="second", name="Second")
    assert message(await home.add(OTHER_HOST)) == ""
    network[HOST], network[OTHER_HOST] = network[OTHER_HOST], network[HOST]
    await home.clock.forward(BACK_AGAIN)

    assert message(await home.add()) == (
        "AC2889/10 Second is already set up. Its address was changed from 192.0.2.2 to 192.0.2.1.\n\n" + HINT
    )
    assert message(await home.add(OTHER_HOST)) == (
        "AC2729/10 Test device is already set up. Its address was changed from 192.0.2.1 to 192.0.2.2."
    )
    assert await home.follows(added, within=MINUTE)


# Starting Home Assistant

# What the versions have stored so far. People keep these entries when they update.
ENTRIES = {
    "without a status, until v0.20": {"data": {"host": HOST}},
    "with a status": {"data": {"host": HOST, "status": "of the device"}},
    "with a changed address": {"data": {"host": "192.0.2.99"}, "options": {"host": HOST}},
}


@pytest.mark.parametrize("entry", ENTRIES.values(), ids=ENTRIES)
@pytest.mark.parametrize(
    ("name", "model"),
    [("AC2729", "AC2729"), ("AC0850-11", "AC0850/11 AWS_Philips_AIR"), ("AC0850-31", "AC0850/31 AWS_Philips_AIR")],
)
async def test_start_with_stored_entry(
    home: Home, network: SimulatedNetwork, name: str, model: str, entry: dict
) -> None:
    """Entries from older versions still give the same entities."""
    device = network[HOST] = make_device(name)
    data = {"model": model, "name": "Test device", "device_id": "test-device-id"} | entry["data"]
    if "status" in data:
        data["status"] = device.status

    await home.start(**entry | {"data": data, "unique_id": "test-device-id"})

    assert home.entry.state is ConfigEntryState.LOADED
    found = er.async_entries_for_config_entry(er.async_get(home.hass), home.entry.entry_id)
    expected = re.findall(r"^  unique_id: \"(.*)\"$", (DEVICES / f"{name}.txt").read_text(encoding="utf-8"), re.M)
    assert sorted(entity.unique_id for entity in found) == sorted(expected)


@ALL_PROBLEMS
@pytest.mark.parametrize("with_status", [True, False], ids=["with status", "without status"])
async def test_start_with_problem(home: Home, device: SimulatedDevice, problem: Problem, with_status: bool) -> None:
    """A device that doesn't work at the start is there once it works."""
    device.fail(problem)
    data = {"host": HOST, "model": "AC2729", "name": "Test device", "device_id": "test-device-id"}
    if with_status:
        data["status"] = device.status

    await home.start(data=data)
    await home.clock.forward(10 * MINUTE)
    device.recover()

    assert await home.follows(device, within=BACK_AGAIN)
    assert len(device.connections) == 1


@pytest.mark.parametrize("problem", [None, Problem.QUIET], ids=["works", "quiet"])
async def test_start_never_shows_old_values(home: Home, device: SimulatedDevice, problem: Problem | None) -> None:
    """The stored status is from when the device was added, so we don't show it."""
    data = {"host": HOST, "model": "AC2729", "name": "Test device", "device_id": "test-device-id"}
    data["status"] = device.status
    device.change(pm25=321, pwr="0")
    if problem:
        device.fail(problem)
    sensor, fan = record(home), record(home, "fan.test_device")

    await home.start(data=data)
    await home.clock.forward(2 * MINUTE)
    if problem:
        assert set(sensor) == set(fan) == {"unavailable"}
        device.recover()
        await home.clock.forward(BACK_AGAIN)

    assert set(sensor) <= {"unavailable", "321"}
    assert set(fan) <= {"unavailable", "off"}
    assert (shown(home), shown(home, "fan.test_device")) == ("321", "off")


async def test_add_again_after_start_with_problem(home: Home, device: SimulatedDevice) -> None:
    """If a device was missing at the start and is back, adding it again makes it work at once."""
    await home.add()
    await home.unload()
    device.fail(Problem.UNREACHABLE)
    await home.clock.run(home.hass.config_entries.async_setup(home.entry.entry_id))
    assert home.entry.state is ConfigEntryState.SETUP_RETRY
    device.recover()

    assert message(await home.add()) == "AC2729/10 Test device is already set up at this address."
    assert await home.follows(device)


async def test_start_without_status_and_other_device(home: Home, network: SimulatedNetwork) -> None:
    """An old entry must not adopt the device that has its address now."""
    await home.add_other(network, HOST)
    data = {"host": HOST, "model": "AC2729", "name": "Test device", "device_id": "test-device-id"}
    entry = MockConfigEntry(domain=DOMAIN, unique_id="test-device-id", data=data)
    entry.add_to_hass(home.hass)
    await home.clock.run(home.hass.config_entries.async_setup(entry.entry_id))

    assert entry.state is ConfigEntryState.SETUP_RETRY
    assert "status" not in entry.data


# Another device at the same address


def shown(home: Home, entity: str = SENSOR) -> str:
    """Return what Home Assistant shows."""
    return home.hass.states.get(entity).state


async def switch_off(home: Home, entity: str) -> None:
    """Switch a device off."""
    await home.hass.services.async_call("fan", "turn_off", {"entity_id": entity}, blocking=True)


@pytest.mark.parametrize("model", ["AC2729", "AC2889"], ids=["same model", "other model"])
async def test_other_device_takes_address(
    home: Home, network: SimulatedNetwork, added: SimulatedDevice, model: str
) -> None:
    """If another device gets the address, we neither show its values nor control it."""
    network[OTHER_HOST] = network.pop(HOST)
    other = network[HOST] = make_device(model, DeviceId="second", name="Second")
    await home.clock.forward(BACK_AGAIN)

    assert shown(home) == "unavailable"
    await switch_off(home, "fan.test_device")
    assert other.commands == []

    # Later it gets its old address back
    network[HOST] = network.pop(OTHER_HOST)
    assert await home.follows(added, within=BACK_AGAIN)


async def test_devices_swap_addresses(home: Home, network: SimulatedNetwork, added: SimulatedDevice) -> None:
    """If two devices have swapped their addresses, none is controlled in place of the other."""
    other = await home.add_other(network, OTHER_HOST)
    network[HOST], network[OTHER_HOST] = other, added
    await home.clock.forward(BACK_AGAIN)

    assert (shown(home), shown(home, "sensor.second_pm2_5")) == ("unavailable", "unavailable")
    await switch_off(home, "fan.test_device")
    await switch_off(home, "fan.second")
    assert added.commands == other.commands == []


async def test_other_device_is_not_disturbed(home: Home, network: SimulatedNetwork, added: SimulatedDevice) -> None:
    """The old device must not take the updates away from the one that has its address now."""
    network[OTHER_HOST] = network.pop(HOST)
    await home.clock.forward(BACK_AGAIN)
    other = await home.add_other(network, HOST)
    await home.clock.forward(2 * BACK_AGAIN)
    attempts = other.attempts

    for minute in range(20):
        other.change(pm25=200 + minute)
        await home.clock.forward(MINUTE)
        assert (shown(home), shown(home, "sensor.second_pm2_5")) == ("unavailable", str(200 + minute))
    assert other.attempts == attempts


async def test_quiet_other_device_is_not_disturbed(
    home: Home, network: SimulatedNetwork, added: SimulatedDevice
) -> None:
    """A device without news is only silent. The old one must not take that for a free address."""
    network[OTHER_HOST] = network.pop(HOST)
    await home.clock.forward(BACK_AGAIN)
    other = await home.add_other(network, HOST)
    other.delay = 5
    await home.clock.forward(60 * MINUTE)

    assert len(other.connections) == 1


# Losing the connection


async def test_no_interruption(home: Home, added: SimulatedDevice) -> None:
    """As long as the device reports something, we keep the connection."""
    attempts = added.attempts
    for _ in range(30):
        assert await home.follows(added)
        await home.clock.forward(2 * MINUTE)
    assert added.attempts == attempts


@ALL_PROBLEMS
@pytest.mark.parametrize("minutes", [1, 3, 20])
async def test_lose_connection(home: Home, added: SimulatedDevice, problem: Problem, minutes: int) -> None:
    """After a problem, the values are right again without any help."""
    added.fail(problem)
    await home.clock.forward(minutes * MINUTE)
    added.recover()

    assert await home.follows(added, within=BACK_AGAIN)
    assert len(added.connections) == 1


@pytest.mark.parametrize("lost_answers", [0, 1, 2])
async def test_lost_answer(home: Home, added: SimulatedDevice, lost_answers: int) -> None:
    """We reconnect to a quiet device. If an answer gets lost, we still don't miss anything."""
    attempts = added.attempts
    states = record(home)
    added.lost_answers = lost_answers
    while added.attempts == attempts:
        await home.clock.forward(1)

    for _ in range(MINUTE):
        assert await home.follows(added)
    assert added.attempts == attempts + 1 + lost_answers
    assert "unavailable" not in states
    assert len(added.connections) == 1


async def test_back_with_new_values(home: Home, added: SimulatedDevice) -> None:
    """When a device is back, we never show the values from before."""
    added.fail(Problem.NO_ANSWER)
    await home.clock.forward(5 * MINUTE)
    added.change(pm25=321)
    states = record(home)
    added.recover()
    await home.clock.forward(BACK_AGAIN)

    assert states[0] == "321"


async def test_commands_to_missing_device(home: Home, added: SimulatedDevice) -> None:
    """A device that is gone gets no commands, not even later."""
    added.fail(Problem.NO_ANSWER)
    await home.clock.forward(5 * MINUTE)
    await switch_off(home, "fan.test_device")
    added.recover()
    await home.clock.forward(BACK_AGAIN)

    assert added.commands == []


@ALL_PROBLEMS
async def test_command_without_answer(home: Home, added: SimulatedDevice, problem: Problem) -> None:
    """The user is told soon that a command didn't work, and we check if the device is gone."""
    added.fail(problem)

    with pytest.raises(HomeAssistantError, match=r"^AC2729/10 Test device does not answer"):
        await home.clock.run(switch_off(home, "fan.test_device"), limit=15)
    assert shown(home, "fan.test_device") == "on"

    await home.clock.forward(MINUTE)
    if problem is not Problem.QUIET:  # a new connection is possible, but it's silent
        assert shown(home, "fan.test_device") == "unavailable"
    added.recover()
    assert await home.follows(added, within=BACK_AGAIN)


@pytest.mark.parametrize("lost_answers", [1, 2, 4], ids=["command", "one attempt", "all attempts"])
async def test_lost_command(home: Home, added: SimulatedDevice, lost_answers: int) -> None:
    """A device that still reports stays available, even if it misses a command and our attempts to connect."""
    states = record(home)
    added.lost_answers = lost_answers
    click = asyncio.ensure_future(switch_off(home, "fan.test_device"))
    for _ in range(MINUTE):
        assert await home.follows(added)
    with pytest.raises(HomeAssistantError):
        await click

    assert added.lost_answers == 0
    assert "unavailable" not in states
    assert len(added.connections) == 1
    await switch_off(home, "fan.test_device")
    assert shown(home, "fan.test_device") == "off"


async def test_many_commands_without_answer(home: Home, added: SimulatedDevice) -> None:
    """Clicking again and again doesn't keep us from noticing that the device is gone."""
    added.fail(Problem.NO_ANSWER)
    clicks = []
    for _ in range(20):
        clicks.append(asyncio.ensure_future(switch_off(home, "fan.test_device")))
        await home.clock.forward(3)

    assert shown(home, "fan.test_device") == "unavailable"
    await home.clock.run(asyncio.gather(*clicks, return_exceptions=True))
    assert added.commands == []


@pytest.mark.parametrize("seconds", [1, 9, 10, 11, 12, 30, 60])
async def test_unload_with_command(home: Home, added: SimulatedDevice, seconds: int) -> None:
    """Nothing is left if a device is disabled while a command waits for its answer."""
    added.fail(Problem.NO_ANSWER)
    click = asyncio.ensure_future(switch_off(home, "fan.test_device"))
    await home.clock.forward(seconds)
    await home.unload()
    attempts = added.attempts
    await home.clock.forward(10 * MINUTE)

    assert (added.attempts, added.waiting, added.connections) == (attempts, 0, [])
    with pytest.raises(HomeAssistantError):
        await click


async def test_unreadable_status(home: Home, added: SimulatedDevice) -> None:
    """A status that can't be read only interrupts the updates for a moment."""
    added.send_garbage()

    assert await home.follows(added, within=MINUTE)
    assert len(added.connections) == 1


@ALL_PROBLEMS
async def test_gone_for_long(
    home: Home, added: SimulatedDevice, problem: Problem, caplog: pytest.LogCaptureFixture
) -> None:
    """If a device is gone, we close the connection, and the user sees it. The log tells it once."""
    added.fail(problem)
    await home.clock.forward(5 * MINUTE)

    if problem is not Problem.QUIET:  # a new connection is possible, but it's silent
        assert shown(home) == shown(home, "fan.test_device") == "unavailable"
        assert not added.connections
    await home.clock.forward(60 * MINUTE)
    added.recover()
    assert await home.follows(added, within=BACK_AGAIN)
    assert len(warnings(caplog)) == (problem is not Problem.QUIET)


# Changing and removing a device


async def test_rename(home: Home, added: SimulatedDevice) -> None:
    """A new title doesn't interrupt the connection."""
    attempts = added.attempts
    home.hass.config_entries.async_update_entry(home.entry, title="Bedroom")

    assert await home.follows(added)
    assert added.attempts == attempts


async def test_change_address(home: Home, network: SimulatedNetwork, added: SimulatedDevice) -> None:
    """The user can enter a new address."""
    network[OTHER_HOST] = network.pop(HOST)

    result = await home.change_address(OTHER_HOST)

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert await home.follows(added, within=MINUTE)
    assert len(added.connections) == 1


async def test_change_address_back(home: Home, network: SimulatedNetwork, added: SimulatedDevice) -> None:
    """The user can go back to the first address."""
    network[OTHER_HOST] = network.pop(HOST)
    await home.change_address(OTHER_HOST)
    network[HOST] = network.pop(OTHER_HOST)
    await home.change_address(HOST)

    assert await home.follows(added, within=MINUTE)
    assert len(added.connections) == 1


@WRONG_ADDRESSES
async def test_change_address_to_wrong_one(home: Home, added: SimulatedDevice, host: str) -> None:
    """Something that can't be an address is refused at once, and the old one stays."""
    result = await home.change_address(host)
    assert result["errors"] == {CONF_HOST: "host"}
    assert await home.follows(added)


async def test_change_address_to_other_device(home: Home, network: SimulatedNetwork, added: SimulatedDevice) -> None:
    """The address of another device is refused."""
    other = network[OTHER_HOST] = make_device(DeviceId="another-device-id")

    result = await home.change_address(OTHER_HOST)

    assert result["errors"] == {CONF_HOST: "different_device"}
    assert not other.connections
    assert await home.follows(added)


@ALL_PROBLEMS
async def test_change_address_with_problem(
    home: Home, network: SimulatedNetwork, added: SimulatedDevice, problem: Problem
) -> None:
    """An address without a working device is refused, the old one stays, and the user can try again."""
    other = network[OTHER_HOST] = make_device()
    other.fail(problem)

    result = await home.change_address(OTHER_HOST)

    assert result["errors"]
    assert not other.connections
    assert await home.follows(added)

    other.recover()
    result = await home.enter(result, OTHER_HOST)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert await home.follows(other, within=MINUTE)


async def test_reload(home: Home, added: SimulatedDevice) -> None:
    """A device can be reloaded."""
    assert await home.clock.run(home.hass.config_entries.async_reload(home.entry.entry_id))

    assert await home.follows(added)
    assert len(added.connections) == 1


async def test_unload(home: Home, added: SimulatedDevice) -> None:
    """Nothing is left after a device was disabled."""
    await home.unload()

    assert not added.connections
    attempts = added.attempts
    await home.clock.forward(10 * MINUTE)
    assert (added.attempts, added.waiting) == (attempts, 0)


@ALL_PROBLEMS
@pytest.mark.parametrize("seconds", [60, 179, 180, 181, 190, 400])
async def test_unload_with_problem(home: Home, added: SimulatedDevice, problem: Problem, seconds: int) -> None:
    """A device can be disabled at any time, and it can be enabled again."""
    added.fail(problem)
    await home.clock.forward(seconds)
    await home.unload()

    assert home.entry.state is ConfigEntryState.NOT_LOADED
    assert not added.connections
    attempts = added.attempts
    await home.clock.forward(10 * MINUTE)
    assert (added.attempts, added.waiting) == (attempts, 0)

    added.recover()
    assert await home.clock.run(home.hass.config_entries.async_setup(home.entry.entry_id))
    assert await home.follows(added)
