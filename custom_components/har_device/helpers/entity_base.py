from __future__ import annotations

from typing import Optional

from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from homeassistant.helpers.device_registry import DeviceInfo


class HarEntityBase:
    def __init__(self, coordinator: DataUpdateCoordinator, vin: str) -> None:
        self.coordinator = coordinator
        self.vin = vin

    @property
    def should_poll(self) -> bool:
        return False

    @property
    def available(self) -> bool:
        return self.coordinator.last_update_success

    @property
    def device_info(self) -> DeviceInfo:
        return DeviceInfo(
            identifiers={("gtmc_car", self.vin)},
            manufacturer="GTMC",
            model="GAC Toyota Car",
            name=f"丰云行车辆 ({self.vin[-6:]})",
        )

