from __future__ import annotations

import logging
from typing import Any

from homeassistant.components.lock import LockEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from homeassistant.config_entries import ConfigEntry

from .const import DOMAIN
from .helpers.entity_base import HarEntityBase
from .client.http_client import HarHttpClient

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback) -> None:
    store = hass.data[DOMAIN][entry.entry_id]
    coordinator: DataUpdateCoordinator = store["coordinator"]
    client: HarHttpClient = store["client"]
    vin = entry.data.get("vin")
    
    async_add_entities([GtmcLock(coordinator, client, vin)])


class GtmcLock(HarEntityBase, LockEntity):
    def __init__(self, coordinator: DataUpdateCoordinator, client: HarHttpClient, vin: str) -> None:
        super().__init__(coordinator, vin)
        self._client = client
        self._attr_name = "车门锁"
        self._attr_unique_id = f"gtmc_{vin}_door_lock"

    @property
    def is_locked(self) -> bool | None:
        data = self.coordinator.data or {}
        val = data.get("lockStatus")
        if val is None:
            return None
        # lockStatus 语义（实证）：
        #   0 = 已锁 / 1 = 未锁
        # 证据链：H5 源码 CONTROL_LOCK 指令 status=0 为"关车门"(上锁)；
        # 实测下发 status=0 上锁指令返回"指令下发成功"，且车辆停放锁定状态
        # 时 getRealTimeCondition 返回 lockStatus=0。
        try:
            return int(val) == 0
        except (TypeError, ValueError):
            return None

    async def async_lock(self, **kwargs: Any) -> None:
        """Lock the car doors."""
        # combinationControl: openCarCode="CONTROL_LOCK", status=0 for lock or 1 for unlock
        # Let's check HAR:
        # Request body: {"vin":"...","phone":"...","userId":"...","carCode":"86","status":0,"openCarCode":"CONTROL_LOCK"} -> Success "指令下发成功"
        # Since status=0 was successful for locking or unlocking? 
        # In lockStatus: 1 is locked. Let's send status=0 for LOCK and status=1 for UNLOCK.
        _LOGGER.debug("Locking vehicle doors")
        await self._client.combination_control(open_car_code="CONTROL_LOCK", status=0)
        # Force a state refresh after command
        await self.coordinator.async_request_refresh()

    async def async_unlock(self, **kwargs: Any) -> None:
        """Unlock the car doors."""
        _LOGGER.debug("Unlocking vehicle doors")
        await self._client.combination_control(open_car_code="CONTROL_LOCK", status=1)
        # Force a state refresh after command
        await self.coordinator.async_request_refresh()
