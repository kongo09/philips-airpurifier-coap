"""Tests that every device has to pass, based on the status of real devices.

For each JSON file in `tests/devices`, a simulated device with this status is added to Home
Assistant. The tests only look at the two ends: what Home Assistant shows and which commands the
device gets. They know nothing about the code in between.
"""

import asyncio
import difflib
import json
import logging
from collections.abc import AsyncGenerator, Iterator
from pathlib import Path
from typing import Any, NamedTuple
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from aioairctrl import CoAPClient
from homeassistant.config_entries import SOURCE_USER, ConfigEntryState
from homeassistant.const import CONF_HOST
from homeassistant.core import HomeAssistant, State
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er

from custom_components import philips_airpurifier_coap as integration

from .simulated_device import SimulatedDevice

DOMAIN = "philips_airpurifier_coap"
DEVICES = Path(__file__).parent / "devices"

# These entities stand for the whole device: switching one of them off switches the device off.
MAIN_DOMAINS = ("fan", "climate", "humidifier")


class Action(NamedTuple):
    """Something a user can do with an entity."""

    service: str
    data: dict[str, Any]
    # What the entity has to show afterwards: "state" or an attribute, and its value
    expected: tuple[str, Any] | None = None
    # Explains the action in the text file
    note: str = ""


@pytest.fixture(params=sorted(path.stem for path in DEVICES.glob("*.json")))
async def device(hass: HomeAssistant, request: pytest.FixtureRequest) -> AsyncGenerator[SimulatedDevice]:
    """Add a simulated device to Home Assistant, the same way a user does."""
    status = json.loads((DEVICES / f"{request.param}.json").read_text(encoding="utf-8"))
    simulated = SimulatedDevice(request.param, status)

    # The web server and the frontend are not needed here
    hass.config.components.update({"http", "frontend"})
    hass.http = MagicMock(async_register_static_paths=AsyncMock())

    # Some devices need a pause between two commands. Don't wait for it.
    real_sleep = asyncio.sleep

    async def short_sleep(delay: float, *args: Any) -> Any:
        return await real_sleep(0 if delay <= 5 else delay, *args)

    with (
        patch.object(CoAPClient, "create", simulated.create),
        patch.object(integration, "add_extra_js_url"),
        patch.object(integration, "get_mac_address", return_value=None),
        patch("asyncio.sleep", short_sleep),
    ):
        flow = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
        await hass.config_entries.flow.async_configure(flow["flow_id"], {CONF_HOST: "192.0.2.1"})
        await hass.async_block_till_done()
        (entry,) = hass.config_entries.async_entries(DOMAIN)
        assert entry.state is ConfigEntryState.LOADED
        await simulated.settle()

        yield simulated

        assert await hass.config_entries.async_unload(entry.entry_id)


def entities(hass: HomeAssistant) -> list[tuple[er.RegistryEntry, State]]:
    """Return all entities of the device and their current states."""
    (entry,) = hass.config_entries.async_entries(DOMAIN)
    found = er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)
    return [(entity, hass.states.get(entity.entity_id)) for entity in sorted(found, key=lambda e: e.entity_id)]


def actions(state: State) -> Iterator[Action]:
    """Return everything a user can do with an entity."""
    attributes = state.attributes

    if state.domain in ("switch", "light", "fan", "humidifier"):
        yield Action("turn_on", {}, ("state", "on"))
        yield Action("turn_off", {}, ("state", "off"))

    if state.domain == "button":
        yield Action("press", {})

    elif state.domain == "climate":
        yield Action("turn_on", {})
        yield Action("turn_off", {}, ("state", "off"))
        for mode in attributes["hvac_modes"]:
            yield Action("set_hvac_mode", {"hvac_mode": mode}, ("state", mode))
        for preset in attributes["preset_modes"]:
            yield Action("set_preset_mode", {"preset_mode": preset}, ("preset_mode", preset))
        for swing in attributes.get("swing_modes", []):
            yield Action("set_swing_mode", {"swing_mode": swing}, ("swing_mode", swing))
        for temperature in (attributes["min_temp"], 21, attributes["max_temp"]):
            yield Action("set_temperature", {"temperature": temperature}, ("temperature", temperature))

    elif state.domain == "fan":
        for preset in attributes.get("preset_modes") or []:
            yield Action("set_preset_mode", {"preset_mode": preset}, ("preset_mode", preset))
        if step := attributes.get("percentage_step"):
            speeds = round(100 / step)
            for speed in range(1, speeds + 1):
                percentage = speed * 100 // speeds
                yield Action("set_percentage", {"percentage": percentage}, ("percentage", percentage))
            yield Action("set_percentage", {"percentage": 0}, ("state", "off"))
        if "oscillating" in attributes:
            for oscillating in (True, False):
                yield Action("oscillate", {"oscillating": oscillating}, ("oscillating", oscillating))

    elif state.domain == "humidifier":
        for mode in sorted(attributes.get("available_modes", [])):
            yield Action("set_mode", {"mode": mode}, ("mode", mode))
        for humidity in (attributes["min_humidity"], attributes["max_humidity"]):
            yield Action("set_humidity", {"humidity": humidity}, ("humidity", humidity))
        # A value between two steps goes to the nearest step
        for humidity, nearest in (
            (attributes["min_humidity"] + 1, attributes["min_humidity"]),
            (attributes["max_humidity"] - 1, attributes["max_humidity"]),
        ):
            if abs(humidity - attributes["humidity"]) > 1:
                yield Action("set_humidity", {"humidity": humidity}, ("humidity", nearest), "nearest step")
        # One more or less than now is the plus or minus button and goes one step further
        now, step = attributes["humidity"], attributes["target_humidity_step"]
        for button, change in (("plus", 1), ("minus", -1)):
            target = max(attributes["min_humidity"], min(now + change * step, attributes["max_humidity"]))
            yield Action("set_humidity", {"humidity": now + change}, ("humidity", target), f"{button} button at {now}")

    elif state.domain == "light":
        if "brightness" in attributes["supported_color_modes"]:
            yield Action("turn_on", {"brightness": 128}, ("state", "on"))
        for effect in attributes.get("effect_list") or []:
            yield Action("turn_on", {"effect": effect}, ("effect", effect))

    elif state.domain == "number":
        for value in (attributes["min"], attributes["max"]):
            yield Action("set_value", {"value": value}, ("state", str(value)))

    elif state.domain == "select":
        for option in attributes["options"]:
            yield Action("select_option", {"option": option}, ("state", option))


async def perform(hass: HomeAssistant, device: SimulatedDevice, state: State, action: Action) -> None:
    """Start from the first status and do something with an entity."""
    await device.reset()
    await hass.services.async_call(
        state.domain, action.service, {"entity_id": state.entity_id, **action.data}, blocking=True
    )
    await device.settle()
    await hass.async_block_till_done()


def as_text(value: Any) -> str:
    """Write a value so that 1 and "1" look different, because devices tell them apart."""
    if isinstance(value, set | frozenset):
        value = sorted(value)
    return json.dumps(value, ensure_ascii=False, default=str)


async def test_result(hass: HomeAssistant, device: SimulatedDevice, request: pytest.FixtureRequest) -> None:
    """The entities, their values and all commands are the same as before.

    If a difference is intended, update the text files with `pytest tests/test_devices.py
    --snapshot-update` and check the changes before you commit them.
    """
    (entry,) = hass.config_entries.async_entries(DOMAIN)
    (registered,) = dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)
    lines = [f"Device: {entry.title}"]
    lines += [f"  {key}: {as_text(getattr(registered, key))}" for key in ("manufacturer", "model", "sw_version")]

    for entity, state in entities(hass):
        lines += ["", entity.entity_id]
        lines += [
            f"  {key}: {as_text(getattr(entity, key))}" for key in ("unique_id", "translation_key", "entity_category")
        ]
        lines.append(f"  state: {as_text(state.state)}")
        lines += [f"  {key}: {as_text(value)}" for key, value in sorted(state.attributes.items())]

        for action in actions(state):
            await perform(hass, device, state, action)
            data = " ".join(f"{key}={as_text(value)}" for key, value in action.data.items())
            sent = ", then ".join(as_text(command) for command in device.commands)
            note = f"({action.note})" if action.note else ""
            lines.append(f"  > {' '.join(filter(None, (action.service, data, note)))} sends {sent or 'nothing'}")

    file = DEVICES / f"{device.name}.txt"
    if request.config.getoption("--snapshot-update"):
        file.write_text("\n".join(lines) + "\n", encoding="utf-8")
    before = file.read_text(encoding="utf-8").splitlines() if file.exists() else []
    changes = list(difflib.unified_diff(before, lines, f"{file.name} (before)", f"{file.name} (now)", n=2, lineterm=""))
    assert not changes, "\n" + "\n".join(changes)


def test_every_result_has_a_device() -> None:
    """A text file without its JSON file is not checked by any test."""
    assert {path.stem for path in DEVICES.glob("*.txt")} == {path.stem for path in DEVICES.glob("*.json")}


async def test_shows_what_was_chosen(hass: HomeAssistant, device: SimulatedDevice) -> None:
    """After every action, the entity shows what the user has chosen."""
    wrong = []
    for _, state in entities(hass):
        for action in actions(state):
            if action.expected is None:
                continue
            await perform(hass, device, state, action)
            after = hass.states.get(state.entity_id)
            key, value = action.expected
            shown = after.state if key == "state" else after.attributes.get(key)
            if shown != value:
                wrong.append(f"{state.entity_id} {action.service} {action.data}: {key} is {shown!r}, not {value!r}")

    assert not wrong, "\n".join(wrong)


async def test_off_switches_the_whole_device_off(hass: HomeAssistant, device: SimulatedDevice) -> None:
    """Fan, heater and humidifier are always off together."""
    main = [state for _, state in entities(hass) if state.domain in MAIN_DOMAINS]
    assert main

    for state in main:
        for action in actions(state):
            if action.expected != ("state", "off"):
                continue
            await perform(hass, device, state, action)
            still_on = [other.entity_id for other in main if hass.states.get(other.entity_id).state != "off"]
            assert not still_on, f"{state.entity_id} {action.service}"


async def test_no_errors(hass: HomeAssistant, device: SimulatedDevice, caplog: pytest.LogCaptureFixture) -> None:
    """Nothing is logged as an error. Home Assistant does this for a unique ID that exists twice."""
    for _, state in entities(hass):
        for action in actions(state):
            await perform(hass, device, state, action)

    errors = [
        record.getMessage()
        for when in ("setup", "call")
        for record in caplog.get_records(when)
        if record.levelno >= logging.ERROR
    ]
    assert not errors, "\n".join(errors)
