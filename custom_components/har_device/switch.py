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

    @property
    def is_on(self) -> bool:
        # 闪灯是触发式动作（App 下发后闪约 80 秒），这里以 lightFlashStatus 为准
        data = self.coordinator.data or {}
        val = data.get("lightFlashStatus")
        try:
            return int(val) > 0
        except (TypeError, ValueError):
            return False

    async def async_turn_on(self, **kwargs: Any) -> None:
        try:
            # H5: executeCommand("1","COMBINATION_FIND_CAR","LIGHT_FLASH")
            await self.client.flash_lights()
        finally:
            await self.coordinator.async_request_refresh()

    async def async_turn_off(self, **kwargs: Any) -> None:
        # 闪灯为一次性触发指令（80 秒后自动停止），无对应停止指令；
        # 关闭开关仅同步本地状态。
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
            # airConditioningType 传 selectAcStatus 返回的真实值（如 "819"），默认 AUTO
            data = self.coordinator.data or {}
            ac_type = str(data.get("ac_type") or "AUTO")
            await self.client.ac_control(status=1, temp=25, ac_type=ac_type)
        finally:
            await self.coordinator.async_request_refresh()

    async def async_turn_off(self, **kwargs: Any) -> None:
        try:
            data = self.coordinator.data or {}
            ac_type = str(data.get("ac_type") or "AUTO")
            await self.client.ac_control(status=0, ac_type=ac_type)
        finally:
            await self.coordinator.async_request_refresh()


