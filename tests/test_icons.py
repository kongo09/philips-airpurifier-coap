"""Tests for the pap icons."""

import json
import re
from pathlib import Path
from unittest.mock import MagicMock
from xml.etree import ElementTree

import pytest

import custom_components.philips_airpurifier_coap as integration
from custom_components.philips_airpurifier_coap.const import ICON, ICONLIST_URL

COMPONENT = Path(integration.__file__).parent
SVG_FILES = sorted((COMPONENT / "icons" / "pap").glob("*.svg"))
ICON_NAMES = {file.stem for file in SVG_FILES}


@pytest.mark.parametrize("file", SVG_FILES, ids=lambda file: file.stem)
def test_svg_can_be_drawn(file: Path) -> None:
    """Home Assistant only draws filled paths in a 24 x 24 box, the rest gets lost."""
    root = ElementTree.parse(file).getroot()
    tags = {element.tag.split("}")[-1] for element in root.iter()}

    assert root.get("viewBox") == "0 0 24 24"
    assert "path" in tags
    assert tags <= {"svg", "g", "path", "defs", "style", "title"}, "convert everything to plain paths"
    assert not [element for element in root.iter() if element.get("transform")], "apply the transforms"


def test_used_icons_exist() -> None:
    """Every icon the integration uses must have an SVG file."""
    used = set(re.findall(r'"pap:([^"]+)"', (COMPONENT / "icons.json").read_text(encoding="utf-8")))
    used |= {icon.removeprefix("pap:") for icon in ICON}

    assert used <= ICON_NAMES


def test_icon_list() -> None:
    """The icon picker gets every icon, with its search words if there are any."""
    iconpath = str(COMPONENT / "icons" / "pap")
    view = integration.ListingView(f"{ICONLIST_URL}/pap", iconpath, MagicMock())
    icons = {icon["name"]: icon["keywords"] for icon in json.loads(view.get_icons_list(iconpath))}
    keywords = json.loads((COMPONENT / "icons" / "keywords.json").read_text(encoding="utf-8"))

    assert set(icons) == ICON_NAMES
    assert set(keywords) <= ICON_NAMES, "search words for an icon that does not exist"
    assert "kindersicherung" in icons["child_lock_button"]
