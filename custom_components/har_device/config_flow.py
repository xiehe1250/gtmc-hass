from __future__ import annotations

from typing import Any, Dict, Optional

import logging
import voluptuous as vol
from homeassistant import config_entries
from homeassistant.data_entry_flow import FlowResult

from .const import DOMAIN
from .client.http_client import HarHttpClient, AuthConfig, RESULT_OK, RESULT_TOKEN_INVALID

_LOGGER = logging.getLogger(__name__)


class HarDeviceConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 1

    @staticmethod
    def _check(res: Dict[str, Any]) -> Optional[str]:
        """把一次试探性请求的结果翻译成表单错误键；None 表示通过。"""
        if res.get("resultCode") == RESULT_OK:
            return None
        if res.get("resultCode") == RESULT_TOKEN_INVALID:
            return "invalid_auth"
        return "cannot_connect"

    async def async_step_user(self, user_input: Optional[Dict[str, Any]] = None) -> FlowResult:
        errors: Dict[str, str] = {}
        if user_input is not None:
            phone = user_input["phone"].strip()
            vin = user_input["vin"].strip()
            user_id = user_input["user_id"].strip()
            token = user_input["token"].strip()

            auth = AuthConfig(token=token)
            client = HarHttpClient(phone=phone, vin=vin, user_id=user_id, auth=auth)
            try:
                # Test connectivity and token validation
                res = await client.get_realtime_condition()
                err = self._check(res)
                if err:
                    errors["base"] = err
                else:
                    await self.async_set_unique_id(vin)
                    self._abort_if_unique_id_configured()
                    return self.async_create_entry(
                        title=f"丰云行车辆 ({vin[-6:]})",
                        data={
                            "phone": phone,
                            "vin": vin,
                            "user_id": user_id,
                            "token": token,
                        },
                    )
            except Exception as e:
                _LOGGER.error("Failed validation in GTMC ConfigFlow: %s", e, exc_info=True)
                errors["base"] = "cannot_connect"
            finally:
                await client.close()

        schema = vol.Schema(
            {
                vol.Required("phone"): str,
                vol.Required("vin"): str,
                vol.Required("user_id"): str,
                vol.Required("token"): str,
            }
        )
        return self.async_show_form(step_id="user", data_schema=schema, errors=errors)

    async def async_step_reauth(self, entry_data: Dict[str, Any]) -> FlowResult:
        """Handle reauthorization."""
        self.entry = self.hass.config_entries.async_get_entry(self.context["entry_id"])
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(self, user_input: Optional[Dict[str, Any]] = None) -> FlowResult:
        """Confirm reauthorization."""
        errors: Dict[str, str] = {}
        if user_input is not None:
            token = user_input["token"].strip()
            phone = self.entry.data["phone"]
            vin = self.entry.data["vin"]
            user_id = self.entry.data["user_id"]

            auth = AuthConfig(token=token)
            client = HarHttpClient(phone=phone, vin=vin, user_id=user_id, auth=auth)
            try:
                res = await client.get_realtime_condition()
                err = self._check(res)
                if err:
                    errors["base"] = err
                else:
                    self.hass.config_entries.async_update_entry(
                        self.entry,
                        data={**self.entry.data, "token": token}
                    )
                    await self.hass.config_entries.async_reload(self.entry.entry_id)
                    return self.async_abort(reason="reauth_successful")
            except Exception as e:
                _LOGGER.error("Failed reauth validation in GTMC: %s", e, exc_info=True)
                errors["base"] = "cannot_connect"
            finally:
                await client.close()

        schema = vol.Schema({vol.Required("token"): str})
        return self.async_show_form(step_id="reauth_confirm", data_schema=schema, errors=errors)
