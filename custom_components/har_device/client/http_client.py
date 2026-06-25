from __future__ import annotations

import base64
import hashlib
import json
import logging
import random
import time
from typing import Any, Dict, Optional
import aiohttp
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from cryptography.hazmat.primitives import padding

class AuthConfig:
    def __init__(self, token: str) -> None:
        self.token = token.strip()


class HarHttpClient:
    """GTMC API Client with cryptographic signature headers."""
    def __init__(self, phone: str, vin: str, user_id: str, auth: AuthConfig) -> None:
        self.base_url = "https://carapp.gtmc.com.cn"
        self.phone = phone
        self.vin = vin
        self.user_id = user_id
        self.auth = auth
        self._session: Optional[aiohttp.ClientSession] = None
        self._logger = logging.getLogger(__name__)

    async def _ensure_session(self) -> aiohttp.ClientSession:
        if self._session is None or self._session.closed:
            self._session = aiohttp.ClientSession()
        return self._session

    def _headers(self, body_json: str) -> Dict[str, str]:
        # Emulate standard app headers and append cryptographic signatures.
        tok = self.auth.token
        timestamp_ms = int(time.time() * 1000)
        nonce = str(random.randint(100000, 999999))
        
        # 1. signature header
        app_key = "88630de1459c14704317dc41b2899f18"
        sig_raw = app_key + nonce + str(timestamp_ms)
        signature = hashlib.sha1(sig_raw.encode("utf-8")).hexdigest().upper()
        
        # 2. X-Request-Signature header
        c = body_json + str(timestamp_ms)
        
        aes_key_b64 = "exuOGsPs93NZsywgOF4TJw=="
        key = base64.b64decode(aes_key_b64)
        padder = padding.PKCS7(128).padder()
        padded_data = padder.update(c.encode("utf-8")) + padder.finalize()
        
        cipher = Cipher(algorithms.AES(key), modes.ECB())
        encryptor = cipher.encryptor()
        ciphertext = encryptor.update(padded_data) + encryptor.finalize()
        
        ciphertext_b64 = base64.b64encode(ciphertext).decode("utf-8")
        x_request_signature = hashlib.md5(ciphertext_b64.encode("utf-8")).hexdigest()
        
        headers = {
            "Host": "carapp.gtmc.com.cn",
            "validationType": "1",
            "appId": "135",
            "source": "0",
            "User-Agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 18_7 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Mobile/15E148/gtmcapp/6.31.0",
            "Referer": "https://carapp.gtmc.com.cn/",
            "userId": self.user_id,
            "appVersion": "6.31.0",
            "platformType": "wechat",
            "Authorization": tok,
            "phone": self.phone,
            "Accept": "*/*",
            "Content-Type": "application/json;charset=utf-8",
            "nonce": nonce,
            "timestamp": str(timestamp_ms),
            "signature": signature,
            "X-Request-Timestamp": str(timestamp_ms),
            "X-Request-Signature": x_request_signature
        }
        return headers

    async def _post(self, url: str, payload: Dict[str, Any], timeout_sec: int = 10) -> Dict[str, Any]:
        """Perform signed POST request."""
        session = await self._ensure_session()
        body_json = json.dumps(payload, separators=(',', ':'), ensure_ascii=False)
        headers = self._headers(body_json)
        
        async with session.post(
            url, 
            headers=headers, 
            data=body_json, 
            timeout=aiohttp.ClientTimeout(total=timeout_sec)
        ) as resp:
            resp.raise_for_status()
            return await resp.json(content_type=None)

    async def get_realtime_condition(self) -> Dict[str, Any]:
        """Get door, lock, window states and total mileage."""
        url = f"{self.base_url}/api/vhcApp/newApp/servicePage/getRealTimeCondition"
        payload = {"vin": self.vin, "phone": self.phone}
        try:
            return await self._post(url, payload, timeout_sec=10)
        except Exception as e:
            self._logger.warning("Failed to fetch real-time condition: %s", e)
            raise

    async def get_vehicle_condition_info(self) -> Dict[str, Any]:
        """Get range (mileageVeh) and fuel proportion (fuelPro)."""
        url = f"{self.base_url}/api/vhcApp/vhcNet/getVhcConditionInfo"
        payload = {"vin": self.vin, "carCode": "86", "userId": self.user_id}
        try:
            return await self._post(url, payload, timeout_sec=10)
        except Exception as e:
            self._logger.warning("Failed to fetch vehicle condition info: %s", e)
            raise

    async def get_vehicle_position_info(self) -> Dict[str, Any]:
        """Get longitude and latitude of the car."""
        url = f"{self.base_url}/api/vhcApp/vhcNet/getVhcPositionInfo"
        payload = {"vin": self.vin}
        try:
            return await self._post(url, payload, timeout_sec=10)
        except Exception as e:
            self._logger.warning("Failed to fetch position: %s", e)
            raise

    async def combination_control(self, open_car_code: str, status: int) -> Dict[str, Any]:
        """Control locks (open_car_code='CONTROL_LOCK') or flash lights (open_car_code='LIGHT_FLASH')."""
        url = f"{self.base_url}/api/vhcApp/newApp/carControl/combinationControl"
        payload = {
            "vin": self.vin,
            "phone": self.phone,
            "userId": self.user_id,
            "carCode": "86",
            "status": status,
            "openCarCode": open_car_code
        }
        try:
            return await self._post(url, payload, timeout_sec=15)
        except Exception as e:
            self._logger.warning("Command failed for %s: %s", open_car_code, e)
            raise

    async def get_ac_status(self) -> Dict[str, Any]:
        """Get air conditioner status (on/off, temperature, remaining time)."""
        url = f"{self.base_url}/api/vhcApp/newApp/AC/selectAcStatus"
        payload = {"vin": self.vin, "phone": self.phone, "carCode": "86"}
        try:
            return await self._post(url, payload, timeout_sec=10)
        except Exception as e:
            self._logger.warning("Failed to fetch AC status: %s", e)
            raise

    async def ac_control(self, status: int, temp: int = 25) -> Dict[str, Any]:
        """Control Air Conditioning (status=1 to turn ON, status=0 to turn OFF)."""
        url = f"{self.base_url}/api/vhcApp/newApp/carControl/combinationControl"
        if status == 1:
            payload = {
                "vin": self.vin,
                "phone": self.phone,
                "userId": self.user_id,
                "carCode": "86",
                "status": "1",
                "openCarCode": "AC",
                "combinationContent": "",
                "airConditioningType": "AUTO",
                "airConditionTemperature": temp
            }
        else:
            payload = {
                "vin": self.vin,
                "userId": self.user_id,
                "carCode": "86",
                "openCarCode": "AC",
                "phone": self.phone,
                "airConditionTemperature": temp,
                "frontDefogger": "CLOSE",
                "rearDefogger": "CLOSE",
                "status": 0,
                "airConditioningType": "AUTO",
                "seatStatus": 0,
                "seatList": []
            }
        try:
            return await self._post(url, payload, timeout_sec=15)
        except Exception as e:
            self._logger.warning("AC control failed: %s", e)
            raise

    async def close(self) -> None:
        if self._session and not self._session.closed:
            await self._session.close()


