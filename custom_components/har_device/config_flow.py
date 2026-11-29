"""Config flow for GTMC (丰云行) integration.

提供两条配置路径：
1. HAR 导入（推荐）：手机抓包导出 HAR，粘贴内容后自动提取全部凭据
2. 手动填写：phone/vin/user_id/token 四项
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
    # ------------------------------------------------------------------
    async def async_step_user(self, user_input: Optional[Dict[str, Any]] = None) -> FlowResult:
        return self.async_show_menu(step_id="user", menu_options=["har_import", "manual"])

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
    # Reauth：直接让用户贴新 token（保持原行为，最短路径）
    # ------------------------------------------------------------------
    async def async_step_reauth(self, entry_data: Dict[str, Any]) -> FlowResult:
        self.entry = self.hass.config_entries.async_get_entry(self.context["entry_id"])
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(self, user_input: Optional[Dict[str, Any]] = None) -> FlowResult:
        errors: Dict[str, str] = {}
        if user_input is not None:
            token = user_input["token"].strip()
            phone = self.entry.data["phone"]
            vin = self.entry.data["vin"]
            user_id = self.entry.data["user_id"]

            client = HarHttpClient(phone=phone, vin=vin, user_id=user_id, auth=AuthConfig(token=token))
            try:
                res = await client.get_realtime_condition()
                err = self._check(res)
                if err:
                    errors["base"] = err
                else:
                    self.hass.config_entries.async_update_entry(
                        self.entry, data={**self.entry.data, "token": token}
                    )
                    await self.hass.config_entries.async_reload(self.entry.entry_id)
                    return self.async_abort(reason="reauth_successful")
            except Exception as e:
                _LOGGER.error("Failed reauth validation in GTMC: %s", e)
                errors["base"] = "cannot_connect"
            finally:
                await client.close()

        schema = vol.Schema({vol.Required("token"): str})
        return self.async_show_form(step_id="reauth_confirm", data_schema=schema, errors=errors)
