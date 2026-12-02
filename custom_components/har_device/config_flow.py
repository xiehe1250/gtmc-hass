"""Config flow for GTMC (丰云行) integration.

提供三条配置路径：
1. 自动登录（推荐）：输入手机号 → 收短信验证码 → 输入验证码，自动换取 Token 并列出车辆
2. HAR 导入：手机抓包导出 HAR，粘贴内容后自动提取全部凭据
3. 手动填写：phone/vin/user_id/token 四项
"""
from __future__ import annotations

import json
import logging
from typing import Any, Dict, Optional

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.data_entry_flow import FlowResult

from .const import DOMAIN
from .client.http_client import HarHttpClient, AuthConfig, RESULT_OK, RESULT_TOKEN_INVALID
from .client.login_client import GtmcLoginClient
from .har_extract import extract_credentials_from_text

_LOGGER = logging.getLogger(__name__)


def _manual_schema(defaults: Dict[str, Any] | None = None) -> vol.Schema:
    d = defaults or {}
    return vol.Schema(
        {
            vol.Required("phone", default=d.get("phone", "")): str,
            vol.Required("vin", default=d.get("vin", "")): str,
            vol.Required("user_id", default=d.get("user_id", "")): str,
            vol.Required("token", default=d.get("token", "")): str,
        }
    )


class HarDeviceConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle a config flow for GTMC Car."""

    VERSION = 1

    def __init__(self) -> None:
        self._har_data: Dict[str, Any] = {}
        self._login: Dict[str, Any] = {}  # 自动登录中间态

    @staticmethod
    def _check(res: Dict[str, Any]) -> Optional[str]:
        """把一次试探性请求的结果翻译成表单错误键；None 表示通过。"""
        if res.get("resultCode") == RESULT_OK:
            return None
        if res.get("resultCode") == RESULT_TOKEN_INVALID:
            return "invalid_auth"
        return "cannot_connect"

    # ------------------------------------------------------------------
    # 入口：选择配置方式
    # 标签直接写在代码里（dict 键为显示文本）——不依赖翻译文件渲染，
    # 避免某些 HA 前端版本 menu_options 翻译不生效导致按钮空白。
    # ------------------------------------------------------------------
    async def async_step_user(self, user_input: Optional[Dict[str, Any]] = None) -> FlowResult:
        return self.async_show_menu(
            step_id="user",
            menu_options={
                "📱 自动登录（推荐 · 只需手机号 + 短信验证码）": "auto_login",
                "📄 HAR 抓包导入（旧方式 · 可选，一般不用）": "har_import",
                "✍️ 手动填写 Token（旧方式 · 可选）": "manual",
            },
        )

    # ------------------------------------------------------------------
    # 路径 0：自动登录（推荐）
    # ------------------------------------------------------------------
    async def async_step_auto_login(self, user_input: Optional[Dict[str, Any]] = None) -> FlowResult:
        """输入手机号 → 发送短信验证码。"""
        errors: Dict[str, str] = {}
        if user_input is not None:
            phone = (user_input.get("phone") or "").strip()
            if not (phone.isdigit() and len(phone) == 11):
                errors["phone"] = "invalid_phone"
            else:
                client = GtmcLoginClient()
                try:
                    res = await client.send_check_code(phone)
                finally:
                    await client.close()
                if res.get("sent"):
                    self._login = {"phone": phone}
                    return await self.async_step_auto_login_code()
                errors["base"] = "code_send_failed"
                self._login = {"phone": phone, "send_err": res.get("err") or ""}
        return self.async_show_form(
            step_id="auto_login",
            data_schema=vol.Schema({vol.Required("phone", default=(self._login.get("phone") or "")): str}),
            errors=errors,
            description_placeholders={
                "send_err": self._login.get("send_err") or "",
            },
        )

    async def async_step_auto_login_code(self, user_input: Optional[Dict[str, Any]] = None) -> FlowResult:
        """输入短信验证码 → 换取 Token → 列出车辆。

        支持两个辅助操作（避免死路）：
          * 返回修改手机号 (back=True)
          * 重新发送验证码 (resend=True)
        """
        errors: Dict[str, str] = {}
        if user_input is not None:
            if user_input.get("back"):
                return await self.async_step_auto_login()
            if user_input.get("resend"):
                phone = self._login.get("phone", "")
                client = GtmcLoginClient()
                try:
                    res = await client.send_check_code(phone)
                finally:
                    await client.close()
                if not res.get("sent"):
                    errors["base"] = "code_send_failed"
                    self._login["login_err"] = res.get("err") or ""
                return self._show_code_form(errors)
            code = (user_input.get("check_code") or "").strip()
            phone = self._login.get("phone", "")
            if not code:
                errors["base"] = "code_empty"
                return self._show_code_form(errors)
            client = GtmcLoginClient()
            try:
                res = await client.login_with_code(phone, code)
                if not res.get("ok"):
                    errors["base"] = "code_invalid"
                    self._login["login_err"] = res.get("err") or ""
                else:
                    jwt = res["jwt"]
                    user_id = res.get("user_id") or ""
                    uuid = res.get("uuid") or ""
                    vins = await client.get_vehicles(phone, jwt, user_id, uuid)
                    if not vins:
                        errors["base"] = "no_vehicles"
                        self._login.update(jwt=jwt, user_id=user_id, uuid=uuid, vins=[])
                    elif len(vins) == 1:
                        return await self._create_from_login(vins[0])
                    else:
                        self._login.update(jwt=jwt, user_id=user_id, uuid=uuid, vins=vins)
                        return await self.async_step_auto_login_pick()
            finally:
                await client.close()
        return self._show_code_form(errors)

    def _show_code_form(self, errors: Dict[str, str]) -> FlowResult:
        return self.async_show_form(
            step_id="auto_login_code",
            data_schema=vol.Schema(
                {
                    vol.Required("check_code", default=""): str,
                    vol.Optional("resend", default=False): bool,
                    vol.Optional("back", default=False): bool,
                }
            ),
            errors=errors,
            description_placeholders={
                "phone": self._login.get("phone", ""),
                "login_err": self._login.get("login_err") or "",
            },
        )

    async def async_step_auto_login_pick(self, user_input: Optional[Dict[str, Any]] = None) -> FlowResult:
        """多车时选择要接入的 VIN。"""
        errors: Dict[str, str] = {}
        vins = self._login.get("vins") or []
        if user_input is not None:
            vin = (user_input.get("vin") or "").strip().upper()
            if vin in vins:
                return await self._create_from_login(vin)
            errors["base"] = "no_vehicles"
        return self.async_show_form(
            step_id="auto_login_pick",
            data_schema=vol.Schema({vol.Required("vin", default=vins[0]): vol.In(vins)}),
            errors=errors,
        )

    async def _create_from_login(self, vin: str) -> FlowResult:
        info = self._login
        client = HarHttpClient(
            phone=info["phone"], vin=vin, user_id=info.get("user_id") or "",
            auth=AuthConfig(token=info["jwt"]),
        )
        try:
            res = await client.get_realtime_condition()
            err = self._check(res)
            if err:
                return self._show_code_form({"base": err})
            await self.async_set_unique_id(vin)
            self._abort_if_unique_id_configured()
            return self.async_create_entry(
                title=f"丰云行车辆 ({vin[-6:]})",
                data={
                    "phone": info["phone"],
                    "vin": vin,
                    "user_id": info.get("user_id") or "",
                    "token": info["jwt"],
                },
            )
        finally:
            await client.close()

    # ------------------------------------------------------------------
    # 路径 1：HAR 导入
    # ------------------------------------------------------------------
    async def async_step_har_import(self, user_input: Optional[Dict[str, Any]] = None) -> FlowResult:
        errors: Dict[str, str] = {}
        if user_input is not None:
            har_text = (user_input.get("har_text") or "").strip()
            if not har_text:
                errors["base"] = "har_empty"
            else:
                info = extract_credentials_from_text(har_text)
                self._har_data = info
                if not info.get("token") or not info.get("vins"):
                    # 提取不出关键字段 → 进入 confirm 页展示原因并允许手动补
                    return await self._show_har_confirm(errors=None, parse_errors=info.get("errors"))
                # 提取完整 → 直接进 confirm
                return await self._show_har_confirm()
        return self.async_show_form(
            step_id="har_import",
            data_schema=vol.Schema({vol.Required("har_text"): str}),
            errors=errors,
            description_placeholders={
                "howto": "手机抓包 → 打开丰云行 app 首页/车辆页 → 导出 HAR，粘贴到下方"
            },
        )

    async def _show_har_confirm(
        self,
        errors: Optional[Dict[str, str]] = None,
        parse_errors: Optional[list] = None,
    ) -> FlowResult:
        info = self._har_data
        vins = info.get("vins") or []
        # 多车时让用户选 VIN
        schema_fields: Dict[Any, Any] = {}
        if vins:
            schema_fields[vol.Required("vin", default=vins[0])] = vol.In(vins)
        if not info.get("phone"):
            schema_fields[vol.Required("phone")] = str
        if not info.get("user_id"):
            schema_fields[vol.Required("user_id")] = str
        if not info.get("token"):
            schema_fields[vol.Required("token")] = str
        if not schema_fields:
            # 全部字段齐了但可能有 parse 提示，仍展示确认页
            schema_fields[vol.Required("vin", default=(vins or [""])[0])] = str
            schema_fields[vol.Required("phone", default=info.get("phone", ""))] = str
            schema_fields[vol.Required("user_id", default=info.get("user_id", ""))] = str
        # token 总是可见可改
        schema_fields[vol.Required("token", default=info.get("token", ""))] = str

        return self.async_show_form(
            step_id="har_confirm",
            data_schema=vol.Schema(schema_fields),
            errors=errors,
            description_placeholders={
                "matched": str(info.get("requests_matched", 0)),
                "parse_errors": "\n".join(parse_errors or []) or "无",
            },
        )

    async def async_step_har_confirm(self, user_input: Optional[Dict[str, Any]] = None) -> FlowResult:
        if user_input is None:
            return await self._show_har_confirm()
        merged = {
            "phone": user_input["phone"].strip(),
            "vin": user_input["vin"].strip().upper(),
            "user_id": user_input["user_id"].strip(),
            "token": user_input["token"].strip(),
        }
        return await self._validate_and_create(merged)

    # ------------------------------------------------------------------
    # 路径 2：手动填写
    # ------------------------------------------------------------------
    async def async_step_manual(self, user_input: Optional[Dict[str, Any]] = None) -> FlowResult:
        errors: Dict[str, str] = {}
        if user_input is not None:
            merged = {
                "phone": user_input["phone"].strip(),
                "vin": user_input["vin"].strip().upper(),
                "user_id": user_input["user_id"].strip(),
                "token": user_input["token"].strip(),
            }
            return await self._validate_and_create(merged, errors=errors)
        return self.async_show_form(step_id="manual", data_schema=_manual_schema(), errors=errors)

    # ------------------------------------------------------------------
    # 公共：校验 + 建立条目
    # ------------------------------------------------------------------
    async def _validate_and_create(
        self, data: Dict[str, str], errors: Optional[Dict[str, str]] = None
    ) -> FlowResult:
        errors = errors or {}
        client = HarHttpClient(
            phone=data["phone"], vin=data["vin"], user_id=data["user_id"],
            auth=AuthConfig(token=data["token"]),
        )
        try:
            res = await client.get_realtime_condition()
            err = self._check(res)
            if err:
                errors["base"] = err
            else:
                await self.async_set_unique_id(data["vin"])
                self._abort_if_unique_id_configured()
                return self.async_create_entry(
                    title=f"丰云行车辆 ({data['vin'][-6:]})", data=data,
                )
        except Exception:  # noqa: BLE001
            _LOGGER.exception("GTMC validation failed")
            errors["base"] = "cannot_connect"
        finally:
            await client.close()

        # 校验失败 → 回到对应来源页
        if self._har_data:
            self._har_data.update(data)
            return self._show_har_confirm(errors=errors)
        return self.async_show_form(step_id="manual", data_schema=_manual_schema(data), errors=errors)

    # ------------------------------------------------------------------
    # Reauth：优先自动登录（发码→输码），也可手动贴新 token
    # ------------------------------------------------------------------
    async def async_step_reauth(self, entry_data: Dict[str, Any]) -> FlowResult:
        self.entry = self.hass.config_entries.async_get_entry(self.context["entry_id"])
        self._login = {"phone": entry_data.get("phone", ""), "reauth": True}
        return await self.async_step_reauth_send()

    async def async_step_reauth_send(self, user_input: Optional[Dict[str, Any]] = None) -> FlowResult:
        """reauth：确认手机号并发送验证码。"""
        errors: Dict[str, str] = {}
        phone = self._login.get("phone", "")
        if user_input is not None:
            phone = (user_input.get("phone") or phone).strip()
            client = GtmcLoginClient()
            try:
                res = await client.send_check_code(phone)
            finally:
                await client.close()
            if res.get("sent"):
                self._login.update(phone=phone)
                return await self.async_step_reauth_confirm()
            errors["base"] = "code_send_failed"
            self._login["send_err"] = res.get("err") or ""
        return self.async_show_form(
            step_id="reauth_send",
            data_schema=vol.Schema({vol.Required("phone", default=phone): str}),
            errors=errors,
            description_placeholders={"send_err": self._login.get("send_err") or ""},
        )

    async def async_step_reauth_confirm(self, user_input: Optional[Dict[str, Any]] = None) -> FlowResult:
        errors: Dict[str, str] = {}
        if user_input is not None:
            if user_input.get("back"):
                return await self.async_step_reauth_send()
            if user_input.get("resend"):
                phone = self._login.get("phone", self.entry.data.get("phone", ""))
                client = GtmcLoginClient()
                try:
                    res = await client.send_check_code(phone)
                finally:
                    await client.close()
                if not res.get("sent"):
                    errors["base"] = "code_send_failed"
                return self._show_reauth_form(errors, login_err=(res.get("err") or "") if not res.get("sent") else "")
            code = (user_input.get("check_code") or "").strip()
            token = (user_input.get("token") or "").strip()
            phone = self._login.get("phone", self.entry.data["phone"])
            if code:
                client = GtmcLoginClient()
                try:
                    res = await client.login_with_code(phone, code)
                finally:
                    await client.close()
                if res.get("ok"):
                    token = res["jwt"]
                    user_id = res.get("user_id") or self.entry.data.get("user_id", "")
                else:
                    errors["base"] = "code_invalid"
                    return self._show_reauth_form(errors, login_err=res.get("err") or "")
            if token:
                vin = self.entry.data["vin"]
                user_id = user_id if code else self.entry.data.get("user_id", "")
                hc = HarHttpClient(phone=phone, vin=vin, user_id=user_id, auth=AuthConfig(token=token))
                try:
                    res = await hc.get_realtime_condition()
                    err = self._check(res)
                    if err:
                        errors["base"] = err
                    else:
                        self.hass.config_entries.async_update_entry(
                            self.entry,
                            data={**self.entry.data, "token": token, "user_id": user_id},
                        )
                        await self.hass.config_entries.async_reload(self.entry.entry_id)
                        return self.async_abort(reason="reauth_successful")
                finally:
                    await hc.close()
            else:
                errors["base"] = "code_empty"
        return self._show_reauth_form(errors)

    def _show_reauth_form(self, errors: Dict[str, str], login_err: str = "") -> FlowResult:
        schema = vol.Schema(
            {
                vol.Optional("check_code", default=""): str,
                vol.Optional("token", default=""): str,
                vol.Optional("resend", default=False): bool,
                vol.Optional("back", default=False): bool,
            }
        )
        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=schema,
            errors=errors,
            description_placeholders={"login_err": login_err},
        )
