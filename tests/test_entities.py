from types import SimpleNamespace
import pytest
from custom_components.har_device.switch import GtmcFlashLightSwitch, GtmcAcSwitch
from custom_components.har_device.lock import GtmcLock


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
    async def flash_lights(self):
        self.calls.append(("COMBINATION_FIND_CAR+LIGHT_FLASH", 1))
        return {"success": True}
    async def ac_control(self, status: int, temp: int = 25, ac_type: str = "AUTO"):
        self.calls.append(("AC", status, ac_type))
        return {"success": True}


@pytest.mark.asyncio
async def test_flashlight_switch_states():
    coord = DummyCoordinator({"lightFlashStatus": 0})
    client = DummyClient()
    sw = GtmcFlashLightSwitch(coord, client, "VIN1234567")

    assert sw.is_on is False

    # H5: executeCommand("1","COMBINATION_FIND_CAR","LIGHT_FLASH")
    await sw.async_turn_on()
    assert ("COMBINATION_FIND_CAR+LIGHT_FLASH", 1) in client.calls
    assert ("LIGHT_FLASH", 1) not in client.calls  # 旧错误码不再使用


@pytest.mark.asyncio
async def test_flashlight_invalid_status():
    coord = DummyCoordinator({"lightFlashStatus": None})
    client = DummyClient()
    sw = GtmcFlashLightSwitch(coord, client, "VIN1234567")
    assert sw.is_on is False


@pytest.mark.asyncio
async def test_ac_switch():
    coord = DummyCoordinator({"ac_status": "1", "ac_type": "819"})
    client = DummyClient()
    sw = GtmcAcSwitch(coord, client, "VIN1234567")
    assert sw.is_on is True

    await sw.async_turn_on()
    # airConditioningType 透传 selectAcStatus 的真实值
    assert ("AC", 1, "819") in client.calls
    await sw.async_turn_off()
    assert ("AC", 0, "819") in client.calls


def test_lock_state_semantics():
    # lockStatus: 0=已锁 / 1=未锁 (实证: 上锁指令status=0, 停放锁定状态返回0)
    coord = DummyCoordinator({"lockStatus": 0})
    lock = GtmcLock(coord, DummyClient(), "VIN1234567")
    assert lock.is_locked is True

    coord2 = DummyCoordinator({"lockStatus": 1})
    lock2 = GtmcLock(coord2, DummyClient(), "VIN1234567")
    assert lock2.is_locked is False


@pytest.mark.asyncio
async def test_lock_command_directions():
    client = DummyClient()
    lock = GtmcLock(DummyCoordinator({}), client, "VIN1234567")
    await lock.async_lock()
    assert ("CONTROL_LOCK", 0) in client.calls      # 0=上锁
    await lock.async_unlock()
    assert ("CONTROL_LOCK", 1) in client.calls      # 1=解锁
