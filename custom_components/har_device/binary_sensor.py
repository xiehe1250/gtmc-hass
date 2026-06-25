from __future__ import annotations

from typing import List

from homeassistant.components.binary_sensor import BinarySensorEntity, BinarySensorDeviceClass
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
    
    entities: List[BinarySensorEntity] = [
        GtmcBinarySensor(coordinator, vin, "doorStatus", "车门状态", BinarySensorDeviceClass.DOOR),
        GtmcBinarySensor(coordinator, vin, "windowStatus", "车窗状态", BinarySensorDeviceClass.WINDOW),
        GtmcBinarySensor(coordinator, vin, "headLightStatus", "前大灯状态", BinarySensorDeviceClass.LIGHT),
        GtmcBinarySensor(coordinator, vin, "tailLightStatus", "后尾灯状态", BinarySensorDeviceClass.LIGHT),
    ]
    async_add_entities(entities)


class GtmcBinarySensor(HarEntityBase, BinarySensorEntity):
    def __init__(self, coordinator: DataUpdateCoordinator, vin: str, key: str, name: str, device_class: BinarySensorDeviceClass) -> None:
        super().__init__(coordinator, vin)
        self._key = key
        self._attr_name = name
        self._attr_device_class = device_class
        self._attr_unique_id = f"gtmc_{vin}_{key}"

    @property
    def is_on(self) -> bool | None:
        data = self.coordinator.data or {}
        val = data.get(self._key)
        if val is None:
            return None
        # In GTMC API:
        # doorStatus/windowStatus: 0 = Closed, >0 = Open / Ajar
        # lightStatus: 0 = Off, >0 = On
        try:
            return int(val) > 0
        except ValueError:
            return bool(val)

