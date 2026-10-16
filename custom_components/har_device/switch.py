from __future__ import annotations

from typing import Any, List

from homeassistant.components.switch import SwitchEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from homeassistant.config_entries import ConfigEntry

from .const import DOMAIN
from .client.http_client import HarHttpClient
from .helpers.entity_base import HarEntityBase


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback) -> None:
    store = hass.data[DOMAIN][entry.entry_id]
    coordinator: DataUpdateCoordinator = store["coordinator"]
    client: HarHttpClient = store["client"]
    vin = entry.data.get("vin")
    
    async_add_entities([
        GtmcFlashLightSwitch(coordinator, client, vin),
        GtmcAcSwitch(coordinator, client, vin)
    ])


class GtmcFlashLightSwitch(HarEntityBase, SwitchEntity):
    def __init__(self, coordinator: DataUpdateCoordinator, client: HarHttpClient, vin: str) -> None:
        super().__init__(coordinator, vin)
        self.client = client
        self._attr_name = "寻车闪灯"
        self._attr_unique_id = f"gtmc_{vin}_flash_light"
        self._attr_icon = "mdi:car-light-alert"
        self._is_flashing = False

    @property
    def is_on(self) -> bool:
        # Since light flash is a trigger action, we emulate a toggle switch 
        # that turns itself off shortly, or we check the API lightFlashStatus.
        data = self.coordinator.data or {}
        val = data.get("lightFlashStatus")
        try:
            return int(val) > 0 if val is not None else self._is_flashing
        except ValueError:
            return self._is_flashing

    async def async_turn_on(self, **kwargs: Any) -> None:
        self._is_flashing = True
        self.async_write_ha_state()
        try:
            # Trigger flash lights
            await self.client.combination_control(open_car_code="LIGHT_FLASH", status=1)
        finally:
            self._is_flashing = False
            await self.coordinator.async_request_refresh()

    async def async_turn_off(self, **kwargs: Any) -> None:
        # Flash action usually stops automatically or we can command status=0 to turn off flash.
        try:
            await self.client.combination_control(open_car_code="LIGHT_FLASH", status=0)
        finally:
            self._is_flashing = False
            await self.coordinator.async_request_refresh()


class GtmcAcSwitch(HarEntityBase, SwitchEntity):
    def __init__(self, coordinator: DataUpdateCoordinator, client: HarHttpClient, vin: str) -> None:
        super().__init__(coordinator, vin)
        self.client = client
        self._attr_name = "车载空调"
        self._attr_unique_id = f"gtmc_{vin}_ac"
        self._attr_icon = "mdi:air-conditioner"

    @property
    def is_on(self) -> bool:
        data = self.coordinator.data or {}
        val = data.get("ac_status")
        # 接口返回的 status 可能是字符串 "1"/"0"，也可能是数字，统一按字符串比较
        return val is not None and str(val) == "1"

    async def async_turn_on(self, **kwargs: Any) -> None:
        try:
            await self.client.ac_control(status=1, temp=25)
        finally:
            await self.coordinator.async_request_refresh()

    async def async_turn_off(self, **kwargs: Any) -> None:
        try:
            await self.client.ac_control(status=0, temp=25)
        finally:
            await self.coordinator.async_request_refresh()


