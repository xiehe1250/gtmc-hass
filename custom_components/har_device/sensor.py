from __future__ import annotations

from typing import List

from homeassistant.components.sensor import SensorEntity, SensorDeviceClass
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from homeassistant.config_entries import ConfigEntry

from .const import DOMAIN
from .helpers.entity_base import HarEntityBase


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback) -> None:
    store = hass.data[DOMAIN][entry.entry_id]
    coordinator: DataUpdateCoordinator = store["coordinator"]
    vin = entry.data.get("vin")
    
    entities: List[SensorEntity] = [
        GtmcSensor(coordinator, vin, "mileageTotal", "总里程", "km", SensorDeviceClass.DISTANCE),
        GtmcSensor(coordinator, vin, "mileageVeh", "续航里程", "km", SensorDeviceClass.DISTANCE),
        GtmcSensor(coordinator, vin, "fuelPro", "剩余油量", "%", None, "mdi:gas-station"),
        GtmcSensor(coordinator, vin, "fuelWearAvg", "平均油耗", "L/100km", None, "mdi:fuel"),
        GtmcSensor(coordinator, vin, "ac_temp", "空调设定温度", "°C", SensorDeviceClass.TEMPERATURE),
        GtmcSensor(coordinator, vin, "ac_time_remaining", "空调剩余运行时间", "min", None, "mdi:timer-outline"),
    ]
    
    # Add Location Tracker via attributes or device tracker if preferred, 
    # but basic coordinates can be added as attributes of range sensor.
    async_add_entities(entities)


class GtmcSensor(HarEntityBase, SensorEntity):
    def __init__(self, coordinator: DataUpdateCoordinator, vin: str, key: str, name: str, unit: str, device_class: SensorDeviceClass | None = None, icon: str | None = None) -> None:
        super().__init__(coordinator, vin)
        self._key = key
        self._attr_name = name
        self._attr_native_unit_of_measurement = unit
        self._attr_device_class = device_class
        self._attr_icon = icon
        self._attr_unique_id = f"gtmc_{vin}_{key}"

    @property
    def native_value(self) -> float | int | str | None:
        data = self.coordinator.data or {}
        val = data.get(self._key)
        if val is None:
            return None
        if self._key == "ac_time_remaining":
            try:
                seconds = float(val)
                return round(seconds / 60.0, 1)
            except (ValueError, TypeError):
                return val
        try:
            if isinstance(val, str):
                return float(val) if "." in val else int(val)
            return val
        except ValueError:
            return val

    @property
    def extra_state_attributes(self) -> dict | None:
        if self._key == "mileageVeh":
            data = self.coordinator.data or {}
            # Expose coordinates in range attributes so they are easily accessible
            return {
                "latitude": data.get("latitude"),
                "longitude": data.get("longitude"),
                "refresh_time": data.get("refreshDate"),
            }
        return None

