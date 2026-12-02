from __future__ import annotations

import asyncio
import logging
from datetime import timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.typing import ConfigType
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .const import DOMAIN, PLATFORMS, SCAN_INTERVAL_SECONDS
from .client.http_client import HarHttpClient, AuthConfig, RESULT_OK, RESULT_TOKEN_INVALID


_LOGGER = logging.getLogger(__name__)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    data = entry.data
    phone: str = data.get("phone")
    vin: str = data.get("vin")
    user_id: str = data.get("user_id")
    token: str = data.get("token")
    
    auth = AuthConfig(token=token)
    client = HarHttpClient(phone=phone, vin=vin, user_id=user_id, auth=auth)
    
    interval = timedelta(seconds=SCAN_INTERVAL_SECONDS)

    async def _async_update_data() -> dict[str, Any]:
        try:
            # Concurrently fetch real-time state, range/fuel, and position
            realtime_task = client.get_realtime_condition()
            info_task = client.get_vehicle_condition_info()
            position_task = client.get_vehicle_position_info()
            ac_task = client.get_ac_status()

            realtime, info, position, ac = await asyncio.gather(
                realtime_task, info_task, position_task, ac_task, return_exceptions=True
            )

            # Check for token expiration / kickout (resultCode == 40303)
            for res in (realtime, info, position, ac):
                if not isinstance(res, Exception) and isinstance(res, dict) and res.get("resultCode") == RESULT_TOKEN_INVALID:
                    raise ConfigEntryAuthFailed("Token expired or kicked out")

            merged_data: dict[str, Any] = {}

            # 1. Parse Real-Time Condition
            if not isinstance(realtime, Exception) and realtime.get("resultCode") == RESULT_OK:
                rt_data = realtime.get("data") or {}
                merged_data.update(rt_data)

            # 2. Parse Vehicle Info (Fuel and range)
            if not isinstance(info, Exception) and info.get("resultCode") == RESULT_OK:
                inf_data = info.get("data") or {}
                merged_data.update(inf_data)

            # 3. Parse Position Info
            if not isinstance(position, Exception) and position.get("resultCode") == RESULT_OK:
                pos_data = position.get("data") or {}
                if "longitude" in pos_data:
                    merged_data["longitude"] = pos_data["longitude"]
                if "latitude" in pos_data:
                    merged_data["latitude"] = pos_data["latitude"]

            # 4. Parse AC Info
            if not isinstance(ac, Exception) and ac.get("resultCode") == RESULT_OK:
                ac_data = ac.get("data") or {}
                merged_data["ac_status"] = ac_data.get("status")
                merged_data["ac_temp"] = ac_data.get("settingTemperature")
                merged_data["ac_time_remaining"] = ac_data.get("timeRemaining")
                # H5 车控需要透传 selectAcStatus 的真实类型（如 "819"/"AUTO"）
                merged_data["ac_type"] = ac_data.get("airConditioningType")

            if not merged_data:
                # If everything failed, raise exception
                errors = [str(x) for x in (realtime, info, position, ac) if isinstance(x, Exception)]
                raise UpdateFailed(f"Failed to fetch GTMC data: {errors}")

            return merged_data
        except ConfigEntryAuthFailed:
            # 必须原样抛出：HASS 依靠它触发重新认证（reauth）流程。
            # 若被下面的通用 except 捕获成 UpdateFailed，用户只会看到"更新失败"，
            # 永远等不到重新输入 token 的提示。
            raise
        except Exception as e:
            raise UpdateFailed(str(e))

    coordinator = DataUpdateCoordinator(hass, _LOGGER, name="gtmc_car", update_method=_async_update_data, update_interval=interval)
    
    # Trigger initial load
    await coordinator.async_config_entry_first_refresh()
    
    hass.data.setdefault(DOMAIN, {})
    hass.data[DOMAIN][entry.entry_id] = {"client": client, "coordinator": coordinator}
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    store = hass.data.get(DOMAIN, {})
    item = store.pop(entry.entry_id, None)
    if item and item.get("client"):
        await item["client"].close()
    return unloaded

