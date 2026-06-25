from types import SimpleNamespace
import pytest
from custom_components.har_device.switch import GtmcFlashLightSwitch


class DummyCoordinator:
    def __init__(self, data):
        self.data = data
    async def async_request_refresh(self):
        return None


class DummyClient:
    def __init__(self):
        self.calls = []
    async def combination_control(self, open_car_code: str, status: int):
        self.calls.append((open_car_code, status))
        return {"success": True}


@pytest.mark.asyncio
async def test_flashlight_switch_states():
    coord = DummyCoordinator({"lightFlashStatus": 0})
    client = DummyClient()
    sw = GtmcFlashLightSwitch(coord, client, "VIN1234567")
    
    assert sw.is_on is False
    
    await sw.async_turn_on()
    assert ("LIGHT_FLASH", 1) in client.calls
    
    await sw.async_turn_off()
    assert ("LIGHT_FLASH", 0) in client.calls
