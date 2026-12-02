"""GTMC (丰云行) 验证码自动登录客户端。

协议来源：对 Android App 6.36.0 的完整抓包分析（2026-12）。

流程：
  1. POST /api/appgtmc/AppUserRegisterAction/sendCheckCodeMessage.json
     —— 发送短信验证码（服务器不校验 sign，只需基础表单）
  2. POST /bff/app/userService/appLogin/appUserOneClickLogin
     —— 提交手机号+验证码换取 JWT（30 天有效）
  3. POST /api/vhcApp/urgent/getChangeDealer
     —— 用 JWT 拉取账号下绑定的全部 VIN

签名头与 /api/vhcApp/* 共用同一套体系：
  signature = SHA1(APP_SECRET + nonce + timestamp) 大写
"""
from __future__ import annotations

import hashlib
import logging
import random
import time
from typing import Any, Dict, List, Optional

import aiohttp

_LOGGER = logging.getLogger(__name__)

APP_SECRET = "88630de1459c14704317dc41b2899f18"
BASE_URL = "https://carapp.gtmc.com.cn"
APP_ID = "26121"
APP_VERSION = "6.36.0"
LOGIN_APP_KEY = "5452caf627d8475fd0b8b1e7"

RESULT_OK = 200
ERR_RATE_LIMITED = "1029"  # 当前获取验证码的用户较多，请稍后再试
ERR_CODE_WRONG = "1005"    # 验证码错误


def _sign_headers(
    phone: str = "",
    jwt: str = "",
    user_id: str = "",
    uuid: str = "",
) -> Dict[str, str]:
    """构建 bff/app 与 /api/vhcApp/* 共用的签名头。"""
    ts = int(time.time() * 1000)
    nonce = str(random.randint(0, 999999))
    signature = hashlib.sha1(
        (APP_SECRET + nonce + str(ts)).encode("utf-8")
    ).hexdigest().upper()
    return {
        "appVersion": APP_VERSION,
        "fyxDevice": "1",
        "internalTag": "internalTest",
        "appId": APP_ID,
        "signature": signature,
        "nonce": nonce,
        "timestamp": str(ts),
        "phone": phone,
        "userid": user_id,
        "uuid": uuid,
        "Authorization": jwt,
    }


class GtmcLoginClient:
    """验证码登录 + 车辆列表获取。"""

    def __init__(self, base_url: str = BASE_URL) -> None:
        self.base_url = base_url
        self._session: Optional[aiohttp.ClientSession] = None

    async def _ensure_session(self) -> aiohttp.ClientSession:
        if self._session is None or self._session.closed:
            self._session = aiohttp.ClientSession()
        return self._session

    async def close(self) -> None:
        if self._session and not self._session.closed:
            await self._session.close()

    # ------------------------------------------------------------------
    # 1. 发送短信验证码
    # ------------------------------------------------------------------
    async def send_check_code(self, phone: str) -> Dict[str, Any]:
        """发送短信验证码。

        返回 dict：
          sent=True 表示已发送；否则 err 为服务器文案。
        """
        session = await self._ensure_session()
        form = {
            "isSlidden": "1",
            "appVersion": APP_VERSION,
            "phoneNumber": phone,
            "fyxDevice": "1",
            "randomNumber": str(random.randint(1000, 9999)),
            "time": str(int(time.time() * 1000)),
            "deviceId": "home-assistant",
        }
        try:
            async with session.post(
                f"{self.base_url}/api/appgtmc/AppUserRegisterAction/sendCheckCodeMessage.json",
                data=form,
                headers={"appVersion": APP_VERSION},
                timeout=aiohttp.ClientTimeout(total=15),
            ) as resp:
                data: Dict[str, Any] = await resp.json(content_type=None)
        except Exception as exc:  # noqa: BLE001
            _LOGGER.error("GTMC send_check_code request failed: %s", exc)
            return {"sent": False, "err": "网络请求失败，请稍后重试"}
        _LOGGER.debug("send_check_code response: %s", data)
        if data.get("resultCode") == "1" and data.get("isExceed") == "0":
            return {"sent": True}
        if str(data.get("errCode")) == ERR_RATE_LIMITED:
            return {"sent": False, "err": "发送过于频繁，请约 1 小时后再试"}
        return {"sent": False, "err": data.get("errMsg") or "发送失败"}

    # ------------------------------------------------------------------
    # 2. 验证码登录换 JWT
    # ------------------------------------------------------------------
    async def login_with_code(
        self, phone: str, check_code: str
    ) -> Dict[str, Any]:
        """用手机号 + 短信验证码登录。

        返回 dict：
          ok=True 时包含 jwt / user_id / uuid / vins。
        """
        session = await self._ensure_session()
        payload = {
            "appVersion": APP_VERSION,
            "fyxDevice": "1",
            "checkCode": check_code,
            "deviceId": "home-assistant",
            "deviceType": "1",
            "distinctId": "home-assistant",
            "isValidation": "1",
            "lat": "",
            "lng": "",
            "name": "",
            "phoneName": "Home Assistant",
            "phoneNumber": phone,
            "pushId": "home-assistant",
            "loginToken": "",
            "appKey": LOGIN_APP_KEY,
        }
        try:
            async with session.post(
                f"{self.base_url}/bff/app/userService/appLogin/appUserOneClickLogin",
                json=payload,
                headers=_sign_headers(phone=phone),
                timeout=aiohttp.ClientTimeout(total=15),
            ) as resp:
                data: Dict[str, Any] = await resp.json(content_type=None)
        except Exception as exc:  # noqa: BLE001
            _LOGGER.error("GTMC login request failed: %s", exc)
            return {"ok": False, "err": "网络请求失败，请稍后重试"}
        _LOGGER.debug("login_with_code response keys: %s", list(data.keys()))

        body = data.get("body") or {}
        jwt = (body.get("jwt") or "").strip()
        if not jwt:
            rdata = body.get("rData") or {}
            err_code = str(rdata.get("errCode") or "")
            if err_code == ERR_CODE_WRONG:
                return {"ok": False, "err": "验证码错误，请核对后重试"}
            return {"ok": False, "err": rdata.get("errMsg") or "登录失败"}

        # JWT 自身携带 userId/uuid，避免额外解析
        try:
            import base64 as _b64
            claims_part = jwt.split(".")[1]
            claims_part += "=" * (-len(claims_part) % 4)
            claims = json_loads(_b64.urlsafe_b64decode(claims_part))
        except Exception:  # noqa: BLE001
            claims = {}
        user_id = str(claims.get("userId") or "")
        uuid = str(claims.get("uuid") or "")
        return {"ok": True, "jwt": jwt, "user_id": user_id, "uuid": uuid}

    # ------------------------------------------------------------------
    # 3. 拉取账号下绑定的车辆 (VIN)
    # ------------------------------------------------------------------
    async def get_vehicles(self, phone: str, jwt: str, user_id: str, uuid: str) -> List[str]:
        """返回账号下绑定的全部 VIN 列表。"""
        session = await self._ensure_session()
        headers = _sign_headers(phone=phone, jwt=jwt, user_id=user_id, uuid=uuid)
        headers["Content-Type"] = "application/json"
        payload = {"appVersion": APP_VERSION, "fyxDevice": "1", "phone": phone}
        vins: List[str] = []
        try:
            async with session.post(
                f"{self.base_url}/api/vhcApp/urgent/getChangeDealer",
                json=payload,
                headers=headers,
                timeout=aiohttp.ClientTimeout(total=15),
            ) as resp:
                data = await resp.json(content_type=None)
            for item in data.get("data") or []:
                vin = (item.get("vin") or "").strip().upper()
                if vin:
                    vins.append(vin)
        except Exception as exc:  # noqa: BLE001
            _LOGGER.error("GTMC get_vehicles failed: %s", exc)
        return vins


def json_loads(raw: bytes) -> Dict[str, Any]:
    import json as _json
    return _json.loads(raw.decode("utf-8"))
