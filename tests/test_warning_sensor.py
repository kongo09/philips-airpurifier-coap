"""Tests for the sensors that show the warnings of a device.

Like in `test_devices.py`, the tests only look at what the device reports and what Home Assistant shows.
"""

import json
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

import pytest
from homeassistant.config_entries import SOURCE_USER
from homeassistant.const import CONF_HOST, EVENT_STATE_CHANGED
from homeassistant.core import Event, HomeAssistant
from homeassistant.helpers import entity_registry as er

from .conftest import Clock
from .simulated_device import Problem, SimulatedDevice, SimulatedNetwork

DOMAIN = "philips_airpurifier_coap"
DEVICES = Path(__file__).parent / "devices"
SENSOR = "sensor.test_device_warning"
HUMIDIFIER_SENSOR = "sensor.test_device_humidifier_warning"
WATER_TANK = "binary_sensor.test_device_water_tank"
HOST = "192.0.2.1"

ADD = Callable[..., Awaitable[SimulatedDevice]]


@pytest.fixture
def add(hass: HomeAssistant, network: SimulatedNetwork, clock: Clock) -> ADD:
    """Add a device to Home Assistant that has the status of a real one, apart from some values."""

    async def add_device(name: str, **values: Any) -> SimulatedDevice:
        status = json.loads((DEVICES / f"{name}.json").read_text(encoding="utf-8"))
        device = network[HOST] = SimulatedDevice(name, status | values)
        flow = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
        await clock.run(hass.config_entries.flow.async_configure(flow["flow_id"], {CONF_HOST: HOST}))
        return device

    return add_device


async def report(hass: HomeAssistant, device: SimulatedDevice, **values: int) -> None:
    """Let the device report new values, and don't let time pass."""
    device.change(**values)
    await device.settle()
    await hass.async_block_till_done()


def shown(hass: HomeAssistant, sensor: str = SENSOR) -> tuple[str, list[str]] | None:
    """Return the latest warning and the list of all warnings, or None if there is no such sensor."""
    state = hass.states.get(sensor)
    return state and (state.state, state.attributes.get("warnings"))


def expected(warnings: list[str] | None) -> tuple[str, list[str]] | None:
    """Return what a sensor with these warnings has to show."""
    return None if warnings is None else (warnings[-1] if warnings else "none", warnings)


@pytest.mark.parametrize(
    ("model", "values", "warnings", "humidifier_warnings"),
    [
        ("AC2729", {"err": 0}, [], []),
        # Codes that real devices have reported
        ("AC2729", {"err": 49408}, [], ["no_water"]),
        ("AC2729", {"err": 32768}, [], ["water_tank_missing"]),
        ("AC2729", {"err": 49155}, ["clean_pre_filter"], []),
        ("AC2729", {"err": 49411, "fltsts0": 0}, ["clean_pre_filter"], ["no_water"]),
        ("AC2889", {"err": 193, "fltsts0": 0}, ["clean_pre_filter"], None),
        ("AC2889", {"err": 209, "fltsts0": 0}, ["unknown_warning", "clean_pre_filter"], None),
        ("AC1715", {"D03-64": 49153}, ["clean_pre_filter"], None),
        # The app knows this one as another warning, but we don't know which
        ("AC2889", {"err": 32782}, ["unknown_warning"], None),
        # Newer models report a signed number
        ("AC3421", {"D03240": -16128}, [], ["no_water"]),
        ("AC3421", {"D03240": -16127}, ["clean_pre_filter"], ["no_water"]),
        # Filters are due when their counter is at 0
        ("AC2889", {"fltsts1": 0}, ["replace_hepa_filter"], None),
        ("AC2889", {"fltsts2": 0}, ["replace_active_carbon_filter"], None),
        ("AC2729", {"err": 0, "wicksts": 0}, [], ["replace_wick"]),
        ("AC2729", {"err": 49408, "wicksts": 0}, [], ["no_water", "replace_wick"]),
        ("AC3421", {"D0540E": 0}, ["replace_nanoprotect_filter"], []),
        # This device doesn't have the second filter, but reports 0 for it
        ("AC2939", {"fltsts2": 0}, [], None),
    ],
)
async def test_warnings(
    hass: HomeAssistant,
    add: ADD,
    clock: Clock,
    model: str,
    values: dict[str, int],
    warnings: list[str],
    humidifier_warnings: list[str] | None,
) -> None:
    """The sensors list all warnings. Only humidifiers have the second sensor."""
    await add(model, **values)
    await clock.forward(5)

    assert shown(hass) == expected(warnings)
    assert shown(hass, HUMIDIFIER_SENSOR) == expected(humidifier_warnings)


@pytest.mark.parametrize(
    ("model", "values", "tank", "level"),
    [
        ("AC2729", {"err": 0, "wl": 100}, "on", "100"),
        ("AC2729", {"err": 49153, "wl": 100}, "on", "100"),  # only the pre-filter
        ("AC2729", {"err": 49408, "wl": 100}, "off", "0"),
        ("AC2729", {"err": 49411, "wl": 100}, "off", "0"),  # and the pre-filter
        ("AC2729", {"err": 32768, "wl": 100}, "off", "0"),  # the tank is missing
        # These models don't report a level
        ("AC3421", {"D03240": 0}, "on", None),
        ("AC3421", {"D03240": -16128}, "off", None),
        ("AC3421", {"D03240": -32768}, "off", None),
    ],
)
async def test_water_tank(
    hass: HomeAssistant,
    add: ADD,
    all_entities: None,
    model: str,
    values: dict[str, int],
    tank: str,
    level: str | None,
) -> None:
    """The water tank is not filled if it is empty or missing."""
    await add(model, **values)

    assert hass.states.get(WATER_TANK).state == tank
    state = hass.states.get("sensor.test_device_water_level")
    assert (state and state.state) == level


@pytest.mark.parametrize("model", ["AC2729", "AC3421"])
async def test_water_tank_is_off_for_new_devices(hass: HomeAssistant, add: ADD, model: str) -> None:
    """It is the only sensor that the user has to enable, because the warning tells more."""
    await add(model)

    disabled = [entity_id for entity_id, entity in er.async_get(hass).entities.items() if entity.disabled]
    assert disabled == [WATER_TANK]
    assert hass.states.get(WATER_TANK) is None


async def test_water_tank_stays_for_known_devices(hass: HomeAssistant, add: ADD) -> None:
    """Whoever has the sensor already keeps it after an update."""
    er.async_get(hass).async_get_or_create(
        "binary_sensor", DOMAIN, "AC2729-test-device-id-err", suggested_object_id="test_device_water_tank"
    )
    await add("AC2729", err=0)

    assert hass.states.get(WATER_TANK).state == "on"


async def test_warnings_that_appear_together(hass: HomeAssistant, add: ADD, clock: Clock) -> None:
    """They are registered one second apart, so that the history shows each of them."""
    device = await add("AC2729", err=0)
    history = []

    def record(event: Event) -> None:
        if event.data["entity_id"] == SENSOR:
            history.append((hass.loop.time(), event.data["new_state"].state))

    hass.bus.async_listen(EVENT_STATE_CHANGED, record)
    start = hass.loop.time()
    await report(hass, device, err=49153, fltsts1=0, fltsts2=0)
    # Another status in between must not speed it up
    await report(hass, device, pm25=99)
    await clock.forward(5)

    changes = [(round(time - start), state) for time, state in history]
    assert changes == [(0, "clean_pre_filter"), (1, "replace_active_carbon_filter"), (2, "replace_hepa_filter")]


async def test_latest_warning(hass: HomeAssistant, add: ADD, clock: Clock) -> None:
    """The sensor shows the latest warning. When it is gone, it shows the one before."""
    device = await add("AC2729", err=0, fltsts1=0)
    await clock.forward(5)
    assert shown(hass) == expected(["replace_hepa_filter"])

    device.change(err=49153)
    await clock.forward(5)
    assert shown(hass) == expected(["replace_hepa_filter", "clean_pre_filter"])

    device.change(err=0)
    await clock.forward(5)
    assert shown(hass) == expected(["replace_hepa_filter"])

    device.change(fltsts1=4800)
    await clock.forward(5)
    assert shown(hass) == expected([])


async def test_lost_connection(hass: HomeAssistant, add: ADD, clock: Clock) -> None:
    """The warnings are right again after the device was gone."""
    device = await add("AC2729", err=49153)
    device.fail(Problem.UNREACHABLE)
    await clock.forward(600)
    device.recover()
    device.change(err=49408)
    await clock.forward(300)

    assert shown(hass) == expected([])
    assert shown(hass, HUMIDIFIER_SENSOR) == expected(["no_water"])


async def test_removed_in_between(hass: HomeAssistant, add: ADD, clock: Clock) -> None:
    """The second warning doesn't bring the sensor back if the device is disabled after the first one."""
    device = await add("AC2729", err=0)
    await report(hass, device, err=49153, fltsts1=0)
    assert shown(hass) == expected(["clean_pre_filter"])

    (entry,) = hass.config_entries.async_entries(DOMAIN)
    assert await hass.config_entries.async_unload(entry.entry_id)
    await clock.forward(5)
    assert hass.states.get(SENSOR).state == "unavailable"
