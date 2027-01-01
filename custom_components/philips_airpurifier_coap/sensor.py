"""Philips Air Purifier & Humidifier Sensors."""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Any, cast

from homeassistant.components.sensor import (
    ATTR_STATE_CLASS,
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import (
    ATTR_DEVICE_CLASS,
    CONF_ENTITY_CATEGORY,
    PERCENTAGE,
    EntityCategory,
    UnitOfTime,
)
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.exceptions import PlatformNotReady
from homeassistant.helpers.entity import Entity
from homeassistant.helpers.event import async_call_later
from homeassistant.helpers.typing import StateType

from .config_entry_data import ConfigEntryData
from .const import (
    DOMAIN,
    ERROR_CODE_IGNORED,
    ERROR_CODE_WARNINGS,
    ERROR_CODE_WATER_TANK_MISSING,
    EXTRA_SENSOR_TYPES,
    FILTER_HOURS_LOW,
    FILTER_TYPES,
    FILTER_WARNINGS,
    SENSOR_TYPES,
    WARNING_TYPES,
    DeviceWarning,
    FanAttributes,
    PhilipsApi,
)
from .philips import PhilipsEntity, model_to_class

_LOGGER = logging.getLogger(__name__)

NO_WARNING = "none"
ERROR_CODES = (PhilipsApi.ERROR_CODE, PhilipsApi.NEW_ERROR_CODE, PhilipsApi.NEW2_ERROR_CODE)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: Callable[[list[Entity], bool], None],
) -> None:
    """Set up platform for sensor."""

    config_entry_data: ConfigEntryData = hass.data[DOMAIN][entry.entry_id]

    model = config_entry_data.device_information.model
    status = config_entry_data.latest_status

    model_class = model_to_class.get(model)
    unavailable_filters = []
    unavailable_sensors = []
    extra_sensors = []
    humidifiers = []

    if model_class:
        for cls in reversed(model_class.__mro__):
            cls_unavailable_filters = getattr(cls, "UNAVAILABLE_FILTERS", [])
            unavailable_filters.extend(cls_unavailable_filters)
            cls_unavailable_sensors = getattr(cls, "UNAVAILABLE_SENSORS", [])
            unavailable_sensors.extend(cls_unavailable_sensors)
            cls_extra_sensors = getattr(cls, "EXTRA_SENSORS", [])
            extra_sensors.extend(cls_extra_sensors)
            humidifiers.extend(getattr(cls, "AVAILABLE_HUMIDIFIERS", []))

    filters = [
        _filter
        for _filter, description in FILTER_TYPES.items()
        if _filter in status
        and _filter not in unavailable_filters
        # the device reports the type "none" for a filter it doesn't have
        and status.get(description[FanAttributes.TYPE]) != "none"
    ]

    sensors = (
        [
            PhilipsSensor(hass, entry, config_entry_data, sensor)
            for sensor in SENSOR_TYPES
            if sensor in status and sensor not in unavailable_sensors
        ]
        + [
            PhilipsSensor(hass, entry, config_entry_data, sensor)
            for sensor in EXTRA_SENSOR_TYPES
            if sensor in status and sensor in extra_sensors
        ]
        + [PhilipsFilterSensor(hass, entry, config_entry_data, _filter) for _filter in filters]
    )
    if filters or any(key in status for key in ERROR_CODES):
        sensors += [
            PhilipsWarningSensor(hass, entry, config_entry_data, kind, filters)
            for kind in WARNING_TYPES
            if kind != FanAttributes.HUMIDIFIER_WARNING or humidifiers
        ]

    async_add_entities(sensors, update_before_add=False)


class PhilipsSensor(PhilipsEntity, SensorEntity):
    """Define a Philips AirPurifier sensor."""

    def __init__(
        self,
        hass: HomeAssistant,
        config: ConfigEntry,
        config_entry_data: ConfigEntryData,
        kind: str,
    ) -> None:
        """Initialize the sensor."""

        super().__init__(hass, config, config_entry_data)

        self._model = config_entry_data.device_information.model

        # the sensor could be a normal sensor or an extra sensor
        if kind in SENSOR_TYPES:
            self._description = SENSOR_TYPES[kind]
        else:
            self._description = EXTRA_SENSOR_TYPES[kind]

        self._icon_map = self._description.get(FanAttributes.ICON_MAP)
        self._norm_icon = next(iter(self._icon_map.items()))[1] if self._icon_map is not None else None
        self._attr_state_class = self._description.get(ATTR_STATE_CLASS)
        self._attr_device_class = self._description.get(ATTR_DEVICE_CLASS)
        self._attr_entity_category = self._description.get(CONF_ENTITY_CATEGORY)
        self._attr_translation_key = self._description.get(FanAttributes.LABEL)
        self._attr_native_unit_of_measurement = self._description.get(FanAttributes.UNIT)

        model = config_entry_data.device_information.model
        device_id = config_entry_data.device_information.device_id
        self._attr_unique_id = f"{model}-{device_id}-{kind.lower()}"

        self._attrs: dict[str, Any] = {}
        self.kind = kind

    @property
    def native_value(self) -> StateType:
        """Return the native value of the sensor."""
        value = self._device_status[self.kind]
        convert = self._description.get(FanAttributes.VALUE)
        if convert:
            value = convert(value, self._device_status)
        return cast(StateType, value)

    @property
    def icon(self) -> str:
        """Return the icon of the sensor."""

        # if the sensor has an icon map, use it to determine the icon
        # otherwise, we return the default icon, which might be None and then uses icon translation
        icon = self._norm_icon
        if not self._icon_map:
            return icon

        value = int(self.native_value)
        for level_value, level_icon in self._icon_map.items():
            if value >= level_value:
                icon = level_icon
        return icon


class PhilipsFilterSensor(PhilipsEntity, SensorEntity):
    """Define a Philips AirPurifier filter sensor."""

    def __init__(
        self,
        hass: HomeAssistant,
        config: ConfigEntry,
        config_entry_data: ConfigEntryData,
        kind: str,
    ) -> None:
        """Initialize the filter sensor."""

        super().__init__(hass, config, config_entry_data)

        self._model = config_entry_data.device_information.model

        self._description = FILTER_TYPES[kind]
        self._icon_map = self._description.get(FanAttributes.ICON_MAP)
        self._attr_entity_category = EntityCategory.DIAGNOSTIC
        self._attr_state_class = SensorStateClass.MEASUREMENT

        self._value_key = kind
        self._total_key = self._description[FanAttributes.TOTAL]
        self._type_key = self._description[FanAttributes.TYPE]
        self._attr_translation_key = self._description.get(FanAttributes.LABEL)

        if self._has_total:
            self._attr_native_unit_of_measurement = PERCENTAGE
        else:
            self._attr_native_unit_of_measurement = UnitOfTime.HOURS

        try:
            device_id = self._device_status[PhilipsApi.DEVICE_ID]
            self._attr_unique_id = f"{self._model}-{device_id}-{self._description[FanAttributes.LABEL]}"
        except KeyError as e:
            _LOGGER.exception("Failed retrieving unique_id due to missing key")
            raise PlatformNotReady from e
        except TypeError as e:
            _LOGGER.exception("Failed retrieving unique_id due to type error")
            raise PlatformNotReady from e

        self._attrs: dict[str, Any] = {}

    @property
    def native_value(self) -> StateType:
        """Return the native value of the filter sensor."""
        if self._has_total:
            return self._percentage
        return self._time_remaining

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return the extra state attributes of the filter sensor."""
        if self._type_key in self._device_status:
            self._attrs[FanAttributes.TYPE] = self._device_status[self._type_key]
        # self._attrs[ATTR_RAW] = self._value
        if self._has_total:
            self._attrs[FanAttributes.TOTAL] = self._total
            self._attrs[FanAttributes.TIME_REMAINING] = self._time_remaining
        return self._attrs

    @property
    def _has_total(self) -> bool:
        return self._total_key in self._device_status

    @property
    def _percentage(self) -> float:
        percentage = round(100.0 * self._value / self._total)
        # 0 % means that the filter is due. Some devices ignore a reset before that.
        return 1 if percentage == 0 and self._value > 0 else percentage

    @property
    def _time_remaining(self) -> str:
        return str(round(timedelta(hours=self._value) / timedelta(hours=1)))

    @property
    def _value(self) -> int:
        return self._device_status[self._value_key]

    @property
    def _total(self) -> int:
        return self._device_status[self._total_key]

    @property
    def icon(self) -> str:
        """Return the warning icon if the filter is almost due, otherwise the normal icon."""
        (_, low_icon), (limit, normal_icon) = self._icon_map.items()
        if not self._has_total:
            limit = FILTER_HOURS_LOW
        return low_icon if int(self.native_value) < limit else normal_icon


class PhilipsWarningSensor(PhilipsEntity, SensorEntity):
    """Shows the latest warning of one kind, and all current ones in an attribute."""

    _attr_device_class = SensorDeviceClass.ENUM
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(
        self,
        hass: HomeAssistant,
        config: ConfigEntry,
        config_entry_data: ConfigEntryData,
        kind: FanAttributes,
        filters: list[str],
    ) -> None:
        """Initialize the warning sensor."""
        super().__init__(hass, config, config_entry_data)

        information = config_entry_data.device_information
        self._attr_unique_id = f"{information.model}-{information.device_id}-{kind}"
        self._attr_translation_key = kind
        self._attr_options = [NO_WARNING, *WARNING_TYPES[kind]]
        self._possible = WARNING_TYPES[kind]
        self._filters = filters
        # The latest one is the last one
        self._warnings: list[DeviceWarning] = []
        self._cancel_next: CALLBACK_TYPE | None = None

    @property
    def native_value(self) -> str:
        """Return the latest warning."""
        return self._warnings[-1] if self._warnings else NO_WARNING

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return all current warnings, and the error code to find out what an unknown one means."""
        return {FanAttributes.WARNINGS: list(self._warnings), FanAttributes.ERROR_CODE: self._error_code}

    async def async_added_to_hass(self) -> None:
        """Show the warnings that are there from the start."""
        await super().async_added_to_hass()
        self._update_warnings()

    async def async_will_remove_from_hass(self) -> None:
        """Don't register any more warnings."""
        if self._cancel_next:
            self._cancel_next()

    @callback
    def _handle_coordinator_update(self) -> None:
        """Handle a new status."""
        self._update_warnings()
        super()._handle_coordinator_update()

    @callback
    def _register_next(self, _now: datetime) -> None:
        """Register the next one of several warnings that appeared together."""
        self._cancel_next = None
        self._update_warnings()
        self.async_write_ha_state()

    def _update_warnings(self) -> None:
        """Register new warnings one second apart, so that the history shows each of them."""
        current = self._current_warnings
        self._warnings = [warning for warning in self._warnings if warning in current]
        new = [warning for warning in self._possible if warning in current and warning not in self._warnings]
        if new and not self._cancel_next:
            self._warnings.append(new[0])
            if len(new) > 1:
                self._cancel_next = async_call_later(self.hass, 1, self._register_next)

    @property
    def _error_code(self) -> int:
        return next((self._device_status[key] for key in ERROR_CODES if key in self._device_status), 0)

    @property
    def _current_warnings(self) -> set[DeviceWarning]:
        """Return what the error code and the filter counters tell."""
        warnings = {
            FILTER_WARNINGS[FILTER_TYPES[_filter][FanAttributes.LABEL]]
            for _filter in self._filters
            if self._device_status.get(_filter) == 0
        }
        # Newer models report a signed number
        code = self._error_code & 0xFFFF
        if code == ERROR_CODE_WATER_TANK_MISSING:
            warnings.add(DeviceWarning.WATER_TANK_MISSING)
        code &= ~ERROR_CODE_IGNORED
        for bit, warning in ERROR_CODE_WARNINGS.items():
            if code & bit:
                warnings.add(warning)
                code &= ~bit
        if code:
            warnings.add(DeviceWarning.UNKNOWN)
        return warnings
