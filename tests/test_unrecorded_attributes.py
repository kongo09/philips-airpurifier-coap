"""Tests for attributes that are kept out of the recorder."""

import pytest

from custom_components.philips_airpurifier_coap.const import FanAttributes
from custom_components.philips_airpurifier_coap.philips import model_to_class


@pytest.mark.parametrize("fan_class", sorted(set(model_to_class.values()), key=lambda cls: cls.__name__))
def test_runtime_is_not_recorded(fan_class) -> None:
    """The constantly changing runtime must not reach the recorder."""
    # Home Assistant merges _unrecorded_attributes into this when it defines the
    # class, and passes it to the recorder with every state.
    assert FanAttributes.RUNTIME in fan_class._Entity__combined_unrecorded_attributes
