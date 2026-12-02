from __future__ import annotations

import base64
import hashlib
import json
import logging
import random
import time
import urllib.parse
from typing import Any, Dict, Optional, Tuple

import aiohttp
from cryptography.hazmat.primitives import padding
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

_LOGGER = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# 常量：全部取自对 App 6.34.0 的抓包与前端 bundle 逆向，勿随意改动。
# ---------------------------------------------------------------------------
APP_SECRET = "88630de1459c14704317dc41b2899f18"
AES_KEY_B64 = "exuOGsPs93NZsywgOF4TJw=="
AES_KEY = base64.b64decode(AES_KEY_B64)

BASE_URL = "https://carapp.gtmc.com.cn"
APP_ID = "135"
APP_VERSION = "6.34.0"
PLATFORM_TYPE = "wechat"
DEFAULT_CAR_CODE = "86"

# /api/vhcApp/* 走的是 App 内 WebView 的 UA（不是原生 Alamofire 那个），
# 版本号必须与 appVersion 保持一致。
USER_AGENT = (
    "Mozilla/5.0 (iPhone; CPU iPhone OS 18_7 like Mac OS X) "
    "AppleWebKit/605.1.15 (KHTML, like Gecko) "
    f"Mobile/15E148/gtmcapp/{APP_VERSION}"
)

# 业务返回码（HTTP 状态码恒为 200，须看 resultCode）
RESULT_OK = 200
RESULT_TOKEN_INVALID = 40303


def _nonce() -> str:
    """生成随机 nonce。

    App 的做法是生成 6 位随机串再做 Number() 去掉前导零，因此实际长度是 4~6 位
    （实测约 10% 为 5 位）。randint(0, 999999) 的十进制表示天然符合该分布。
    """
    return str(random.randint(0, 999999))


class AuthConfig:
    def __init__(self, token: str) -> None:
        self.token = token.strip()


class HarHttpClient:
    """GTMC API Client with cryptographic signature headers."""

    def __init__(
        self,
        phone: str,
        vin: str,
        user_id: str,
        auth: AuthConfig,
        car_code: str = DEFAULT_CAR_CODE,
    ) -> None:
        self.base_url = BASE_URL
        self.phone = phone
        self.vin = vin
        self.user_id = user_id
        self.auth = auth
        self.car_code = car_code or DEFAULT_CAR_CODE
        self._session: Optional[aiohttp.ClientSession] = None
        self._logger = logging.getLogger(__name__)

    async def _ensure_session(self) -> aiohttp.ClientSession:
        if self._session is None or self._session.closed:
            self._session = aiohttp.ClientSession()
        return self._session

    # ------------------------------------------------------------------
    # 签名
    # ------------------------------------------------------------------
    def _headers(self, plaintext: str, with_content_type: bool = True) -> Dict[str, str]:
        """按明文计算两个签名头。

        plaintext 的含义随方法而变：
          * POST -> 原始 JSON body
          * GET  -> "k=v&k=v"，值为**未 URL 编码**的原始值
        """
        tok = self.auth.token
        timestamp_ms = int(time.time() * 1000)
        nonce = _nonce()

        # 1) signature = SHA1(app_secret + nonce + timestamp)，大写
        sig_raw = APP_SECRET + nonce + str(timestamp_ms)
        signature = hashlib.sha1(sig_raw.encode("utf-8")).hexdigest().upper()

        # 2) X-Request-Signature = MD5(base64(AES-128-ECB-PKCS7(明文 + timestamp)))
        c = plaintext + str(timestamp_ms)
        padder = padding.PKCS7(128).padder()
        padded_data = padder.update(c.encode("utf-8")) + padder.finalize()

        encryptor = Cipher(algorithms.AES(AES_KEY), modes.ECB()).encryptor()
        ciphertext = encryptor.update(padded_data) + encryptor.finalize()

        ciphertext_b64 = base64.b64encode(ciphertext).decode("utf-8")
        x_request_signature = hashlib.md5(ciphertext_b64.encode("utf-8")).hexdigest()

        headers = {
            "Host": "carapp.gtmc.com.cn",
            "validationType": "1",
            "appId": APP_ID,
            "source": "0",
            "User-Agent": USER_AGENT,
            "Referer": "https://carapp.gtmc.com.cn/",
            "userId": self.user_id,
            "appVersion": APP_VERSION,
            "platformType": PLATFORM_TYPE,
            "Authorization": tok,
            "phone": self.phone,
            "userName": "",
            "Accept": "*/*",
            "nonce": nonce,
            "timestamp": str(timestamp_ms),
            "signature": signature,
            "X-Request-Timestamp": str(timestamp_ms),
            "X-Request-Signature": x_request_signature,
        }
        if with_content_type:
            headers["Content-Type"] = "application/json;charset=utf-8"
        return headers

    # ------------------------------------------------------------------
    # 请求
    # ------------------------------------------------------------------
    async def _post(self, url: str, payload: Dict[str, Any], timeout_sec: int = 10) -> Dict[str, Any]:
        """签名 POST。签名明文就是实际发送的 body 字节。"""
        session = await self._ensure_session()
        body_json = json.dumps(payload, separators=(",", ":"), ensure_ascii=False)
        headers = self._headers(body_json, with_content_type=True)

        async with session.post(
            url,
            headers=headers,
            data=body_json,
            timeout=aiohttp.ClientTimeout(total=timeout_sec),
        ) as resp:
            resp.raise_for_status()
            return await resp.json(content_type=None)

    async def _get(self, url: str, params: Dict[str, Any], timeout_sec: int = 10) -> Dict[str, Any]:
        """签名 GET。

        GET 没有 body，签名明文是 query string，且**值必须用解码后的原始值**
        （例如 city=广州市 而不是 city=%E5%B9%BF%E5%B7%9E%E5%B8%82）。
        另外 App 的 GET 不带 Content-Type。
        """
        session = await self._ensure_session()
        encoded, plaintext = _build_query(params)
        headers = self._headers(plaintext, with_content_type=False)

        async with session.get(
            f"{url}?{encoded}",
            headers=headers,
            timeout=aiohttp.ClientTimeout(total=timeout_sec),
        ) as resp:
            resp.raise_for_status()
            return await resp.json(content_type=None)

    # ------------------------------------------------------------------
    # 只读接口
    # ------------------------------------------------------------------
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
        """Get range (mileageVeh) and fuel proportion (fuelPro).

        6.34.0 起 App 改用了 newApp/servicePage/ 下的新路径，旧路径 vhcNet/ 在
        更早版本中使用。这里先按旧路径请求（保持既有行为），若业务码非 200 再回退
        到新路径，避免厂商切换路径时集成整体失效。
        """
        candidates: Tuple[Tuple[str, Dict[str, Any]], ...] = (
            (
                f"{self.base_url}/api/vhcApp/vhcNet/getVhcConditionInfo",
                {"vin": self.vin, "carCode": self.car_code, "userId": self.user_id},
            ),
            (
                f"{self.base_url}/api/vhcApp/newApp/servicePage/getVhcConditionInfo",
                {"vin": self.vin, "phone": self.phone, "carCode": self.car_code},
            ),
        )
        last: Dict[str, Any] = {}
        for idx, (url, payload) in enumerate(candidates):
            try:
                res = await self._post(url, payload, timeout_sec=10)
            except Exception as e:
                self._logger.warning("getVhcConditionInfo failed on %s: %s", url, e)
                continue
            if res.get("resultCode") == RESULT_OK:
                if idx:
                    self._logger.info("getVhcConditionInfo succeeded via fallback path %s", url)
                return res
            last = res
            # token 失效时不必换路径重试
            if res.get("resultCode") == RESULT_TOKEN_INVALID:
                return res
        return last

    async def get_vehicle_position_info(self) -> Dict[str, Any]:
        """Get longitude and latitude of the car."""
        url = f"{self.base_url}/api/vhcApp/vhcNet/getVhcPositionInfo"
        payload = {"vin": self.vin}
        try:
            return await self._post(url, payload, timeout_sec=10)
        except Exception as e:
            self._logger.warning("Failed to fetch position: %s", e)
            raise

    async def get_ac_status(self) -> Dict[str, Any]:
        """Get air conditioner status (on/off, temperature, remaining time)."""
        url = f"{self.base_url}/api/vhcApp/newApp/AC/selectAcStatus"
        payload = {"vin": self.vin, "phone": self.phone, "carCode": self.car_code}
        try:
            return await self._post(url, payload, timeout_sec=10)
        except Exception as e:
            self._logger.warning("Failed to fetch AC status: %s", e)
            raise

    # ------------------------------------------------------------------
    # 控制接口
    # ------------------------------------------------------------------
    async def combination_control(self, open_car_code: str, status: int) -> Dict[str, Any]:
        """Control locks (open_car_code='CONTROL_LOCK') or flash lights (open_car_code='COMBINATION_FIND_CAR').

        status 语义（取自 App H5 filterMenu 源码，已逐条核对）：
          CONTROL_LOCK         : status=0 上锁(关车门) / status=1 解锁(开车门)
          COMBINATION_FIND_CAR: status=1 闪灯寻车
        """
        url = f"{self.base_url}/api/vhcApp/newApp/carControl/combinationControl"
        payload = {
            "vin": self.vin,
            "phone": self.phone,
            "userId": self.user_id,
            "carCode": self.car_code,
            "status": status,
            "openCarCode": open_car_code,
            "combinationContent": "",
        }
        try:
            return await self._post(url, payload, timeout_sec=15)
        except Exception as e:
            self._logger.warning("Command failed for %s: %s", open_car_code, e)
            raise

    async def flash_lights(self) -> Dict[str, Any]:
        """寻车闪灯（触发式动作，App 下发一次即闪 80 秒）。

        H5 源码: executeCommand("1","COMBINATION_FIND_CAR","LIGHT_FLASH")
        即 openCarCode=COMBINATION_FIND_CAR, combinationContent=LIGHT_FLASH。
        """
        url = f"{self.base_url}/api/vhcApp/newApp/carControl/combinationControl"
        payload = {
            "vin": self.vin,
            "phone": self.phone,
            "userId": self.user_id,
            "carCode": self.car_code,
            "status": 1,
            "openCarCode": "COMBINATION_FIND_CAR",
            "combinationContent": "LIGHT_FLASH",
        }
        try:
            return await self._post(url, payload, timeout_sec=15)
        except Exception as e:
            self._logger.warning("Flash lights command failed: %s", e)
            raise

    async def ac_control(self, status: int, temp: int = 25, ac_type: str = "AUTO") -> Dict[str, Any]:
        """Control Air Conditioning (status=1 to turn ON, status=0 to turn OFF).

        H5 源码: executeCommand(airconditionStatus, "AC", "") —— status 为**字符串**
        （airconditionStatus 来自 type 事件参数，恒为字符串 "1"/"0"）。
        airConditioningType 应传 selectAcStatus 返回的真实值（如 "819"/"AUTO"），
        H5 在 openCarCode=="AC" 时总是附加该字段。
        """
        url = f"{self.base_url}/api/vhcApp/newApp/carControl/combinationControl"
        payload = {
            "vin": self.vin,
            "phone": self.phone,
            "userId": self.user_id,
            "carCode": self.car_code,
            "status": str(status),
            "openCarCode": "AC",
            "combinationContent": "",
            "airConditioningType": ac_type,
        }
        if status == 1:
            # 开空调的完整字段（H5 在有 AC_RECORD 时附加；无记录时最小字段即可下发）
            payload.update(
                {
                    "airConditionTemperature": temp,
                    "frontDefogger": "CLOSE",
                    "rearDefogger": "CLOSE",
                    "seatStatus": 0,
                    "seatList": [],
                }
            )
        try:
            return await self._post(url, payload, timeout_sec=15)
        except Exception as e:
            self._logger.warning("AC control failed: %s", e)
            raise

    async def close(self) -> None:
        if self._session and not self._session.closed:
            await self._session.close()


def _build_query(params: Dict[str, Any]) -> Tuple[str, str]:
    """返回 (URL 编码后的 query, 用于签名的解码后明文)。"""
    encoded = "&".join(
        f"{k}={urllib.parse.quote(str(v), safe='')}" for k, v in params.items()
    )
    plaintext = "&".join(f"{k}={v}" for k, v in params.items())
    return encoded, plaintext
