"""Tests that the texts fit the code, and that every language has the same texts."""

import json
import re
import warnings
from collections.abc import Iterator
from pathlib import Path

import pytest

import custom_components.philips_airpurifier_coap as integration
from custom_components.philips_airpurifier_coap import const
from custom_components.philips_airpurifier_coap.const import OPTIONS, FanAttributes, PresetMode
from custom_components.philips_airpurifier_coap.philips import model_to_class

COMPONENT = Path(integration.__file__).parent
LANGUAGES = sorted((COMPONENT / "translations").glob("*.json"))
STRINGS = json.loads((COMPONENT / "strings.json").read_text(encoding="utf-8"))

ENTITY_TYPES = {
    "binary_sensor": const.BINARY_SENSOR_TYPES,
    "light": const.LIGHT_TYPES,
    "number": const.NUMBER_TYPES,
    "select": const.SELECT_TYPES,
    "sensor": const.SENSOR_TYPES | const.EXTRA_SENSOR_TYPES | const.FILTER_TYPES,
    "switch": const.SWITCH_TYPES,
}


def missing_keys(expected: dict, actual: dict, path: str = "") -> Iterator[str]:
    """List what is missing in actual. If a whole section is missing, list only the section."""
    for key, value in expected.items():
        if key not in actual:
            yield path + key
        elif isinstance(value, dict):
            yield from missing_keys(value, actual[key], f"{path}{key}.")


@pytest.mark.parametrize("platform", ENTITY_TYPES)
def test_entity_names(platform: str) -> None:
    """Every entity has a name, and there are no names without an entity."""
    used = {str(entity[FanAttributes.LABEL]) for entity in ENTITY_TYPES[platform].values()}
    if platform == "sensor":
        used.update(const.WARNING_TYPES)

    assert set(STRINGS["entity"][platform]) == used


def test_select_options() -> None:
    """Every option has a text; the timer only translates "off", its other options like "1h" are shown as they are."""
    used: dict[str, set[str]] = {}
    for select in const.SELECT_TYPES.values():
        used.setdefault(str(select[FanAttributes.LABEL]), set()).update(map(str, select[OPTIONS].values()))
    timer = used.pop(FanAttributes.TIMER)

    assert {name: set(STRINGS["entity"]["select"][name]["state"]) for name in used} == used

    timer_texts = STRINGS["entity"]["select"][FanAttributes.TIMER]["state"]
    assert set(timer_texts) == {"off"}
    assert timer_texts["off"] == "Off"
    assert set(timer_texts) <= timer


def test_all_warnings_are_used() -> None:
    """Every warning belongs to exactly one sensor."""
    assert sorted(sum(const.WARNING_TYPES.values(), ())) == sorted(const.DeviceWarning)


@pytest.mark.parametrize("sensor", const.WARNING_TYPES)
def test_warnings(sensor: FanAttributes) -> None:
    """Every warning has a text, both for the state and for the list of all current warnings."""
    texts = STRINGS["entity"]["sensor"][sensor]
    warnings = set(const.WARNING_TYPES[sensor])

    assert set(texts["state"]) == warnings | {"none"}
    assert set(texts["state_attributes"][FanAttributes.WARNINGS]["state"]) == warnings


def test_fan_modes() -> None:
    """Every mode of every model has a text, and there are no texts for unknown modes."""
    used = {mode for device in model_to_class.values() for mode in getattr(device, "AVAILABLE_PRESET_MODES", {})}
    known = {value for name, value in vars(PresetMode).items() if name.isupper() and isinstance(value, str)}
    texts = set(STRINGS["entity"]["fan"][const.PAP]["state_attributes"]["preset_mode"]["state"])

    assert used <= texts <= known


@pytest.mark.parametrize("flow", ["config", "options"])
def test_setup_dialog(flow: str) -> None:
    """Every step, error, abort reason and final note of the setup dialogs has a text."""
    code = (COMPONENT / "config_flow.py").read_text(encoding="utf-8")
    config, options = code.split("class OptionsFlowHandler")
    code = config if flow == "config" else options
    used = {
        "step": set(re.findall(r'step_id="(\w+)"', code)),
        "error": set(re.findall(r'errors\[\w+\] = "(\w+)"', code)),
        "abort": set(re.findall(r'reason="(\w+)"', code)),
        "create_entry": set(re.findall(r'description="(\w+)"', code)),
    }

    assert {group: set(STRINGS[flow].get(group, {})) for group in used} == used


def placeholders(texts: dict, path: str = "") -> Iterator[tuple[str, set[str]]]:
    """List what is filled in later, such as {name}, for every text."""
    for key, value in texts.items():
        if isinstance(value, dict):
            yield from placeholders(value, f"{path}{key}.")
        else:
            yield path + key, set(re.findall(r"{(\w+)}", value))


@pytest.mark.parametrize("file", LANGUAGES, ids=lambda file: file.stem)
def test_placeholders(file: Path) -> None:
    """A translation must use the same placeholders, otherwise Home Assistant shows the English text."""
    expected = dict(placeholders(STRINGS))

    for text, used in placeholders(json.loads(file.read_text(encoding="utf-8"))):
        assert used == expected.get(text, used), text


@pytest.mark.parametrize("file", LANGUAGES, ids=lambda file: file.stem)
def test_language(file: Path) -> None:
    """English must have the same keys as strings.json, the other languages only get a warning."""
    language = json.loads(file.read_text(encoding="utf-8"))
    missing = list(missing_keys(STRINGS, language))
    extra = list(missing_keys(language, STRINGS))
    message = f"{file.name}: missing {missing}, not needed {extra}"

    if file.stem == "en":
        assert not missing and not extra, message
    elif missing or extra:
        warnings.warn(message, stacklevel=1)
