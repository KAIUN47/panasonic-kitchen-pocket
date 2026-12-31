"""配置流程：邮箱+密码登录 → 发现电饭锅（多台时可选）→ 创建。

还包含：
  - reauth：账号改密码等导致登录失效时，HA 提示重新填密码，不用删了重加。
  - options：可调轮询间隔。
"""
from __future__ import annotations

import logging
from typing import Any

import voluptuous as vol

from homeassistant import config_entries
from homeassistant.const import CONF_EMAIL, CONF_PASSWORD
from homeassistant.core import callback
from homeassistant.data_entry_flow import FlowResult
from homeassistant.helpers.aiohttp_client import async_create_clientsession
from homeassistant.helpers.selector import (
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from . import api as api_mod
from .api import PanasonicApiError, PanasonicAuthError, RiceCookerApi
from .const import (
    CONF_ACCESS_TOKEN,
    CONF_APPLIANCE_ID,
    CONF_PRODUCT_CODE,
    CONF_REFRESH_TOKEN,
    CONF_SCAN_INTERVAL,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
)

_LOGGER = logging.getLogger(__name__)

PASSWORD_SELECTOR = TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD))

DATA_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_EMAIL): str,
        vol.Required(CONF_PASSWORD): PASSWORD_SELECTOR,
    }
)


def _device_label(device: dict[str, Any]) -> str:
    code = device.get("productCode") or "电饭锅"
    return f"{code}（{device.get('applianceId', '')}）"


class RiceCookerConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Panasonic 电饭锅配置流程。"""

    VERSION = 1

    def __init__(self) -> None:
        self._login_data: dict[str, Any] = {}
        self._devices: list[dict[str, Any]] = []

    async def _async_login(
        self, email: str, password: str
    ) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        """登录并返回 (tokens, 账号下的电饭锅列表)。

        Auth0 登录依赖 cookie，所以用独立会话而不是 HA 的共享会话；每次尝试都从
        空 cookie jar 开始，用完即释放。
        """
        session = async_create_clientsession(self.hass, auto_cleanup=False)
        try:
            tokens = await api_mod.login(session, email, password)
            api = RiceCookerApi(
                session, tokens.get("access_token"), tokens.get("refresh_token")
            )
            return tokens, await api.find_rice_cookers()
        finally:
            session.detach()

    # ── 首次添加 ──────────────────────────────────────────────────────
    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        errors: dict[str, str] = {}

        if user_input is not None:
            email = user_input[CONF_EMAIL].strip()
            password = user_input[CONF_PASSWORD]
            try:
                tokens, devices = await self._async_login(email, password)
            except PanasonicAuthError as err:
                _LOGGER.warning("登录失败: %s", err)
                errors["base"] = "auth"
            except PanasonicApiError as err:
                _LOGGER.warning("接口失败: %s", err)
                errors["base"] = "cannot_connect"
            except Exception:  # noqa: BLE001
                _LOGGER.exception("未知错误")
                errors["base"] = "unknown"
            else:
                if not devices:
                    errors["base"] = "no_device"
                else:
                    self._login_data = {
                        CONF_EMAIL: email,
                        CONF_PASSWORD: password,
                        CONF_ACCESS_TOKEN: tokens.get("access_token"),
                        CONF_REFRESH_TOKEN: tokens.get("refresh_token"),
                    }
                    self._devices = devices
                    if len(devices) == 1:
                        return await self._async_create_for_device(devices[0])
                    return await self.async_step_select_device()

        return self.async_show_form(
            step_id="user", data_schema=DATA_SCHEMA, errors=errors
        )

    async def async_step_select_device(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        """账号下有多台电饭锅时，让用户选一台（每台各建一个配置项）。"""
        if user_input is not None:
            chosen = user_input[CONF_APPLIANCE_ID]
            for device in self._devices:
                if device["applianceId"] == chosen:
                    return await self._async_create_for_device(device)
        schema = vol.Schema(
            {
                vol.Required(CONF_APPLIANCE_ID): SelectSelector(
                    SelectSelectorConfig(
                        options=[
                            {
                                "value": d["applianceId"],
                                "label": _device_label(d),
                            }
                            for d in self._devices
                        ],
                        mode=SelectSelectorMode.LIST,
                    )
                )
            }
        )
        return self.async_show_form(step_id="select_device", data_schema=schema)

    async def _async_create_for_device(self, device: dict[str, Any]) -> FlowResult:
        appliance_id = device["applianceId"]
        product_code = device.get("productCode", "SR-AX1")
        await self.async_set_unique_id(appliance_id)
        self._abort_if_unique_id_configured()
        return self.async_create_entry(
            title=f"Panasonic 电饭锅 ({product_code})",
            data={
                **self._login_data,
                CONF_APPLIANCE_ID: appliance_id,
                CONF_PRODUCT_CODE: product_code,
            },
        )

    # ── 重新认证（改密码后恢复） ──────────────────────────────────────
    async def async_step_reauth(
        self, entry_data: dict[str, Any]
    ) -> FlowResult:
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        entry = self._get_reauth_entry()
        errors: dict[str, str] = {}

        if user_input is not None:
            email = user_input[CONF_EMAIL].strip()
            password = user_input[CONF_PASSWORD]
            try:
                tokens, devices = await self._async_login(email, password)
            except PanasonicAuthError as err:
                _LOGGER.warning("重新登录失败: %s", err)
                errors["base"] = "auth"
            except PanasonicApiError as err:
                _LOGGER.warning("重新登录接口失败: %s", err)
                errors["base"] = "cannot_connect"
            except Exception:  # noqa: BLE001
                _LOGGER.exception("重新登录未知错误")
                errors["base"] = "unknown"
            else:
                appliance_id = entry.data.get(CONF_APPLIANCE_ID)
                if not any(d["applianceId"] == appliance_id for d in devices):
                    errors["base"] = "no_device"
                else:
                    return self.async_update_reload_and_abort(
                        entry,
                        data={
                            **entry.data,
                            CONF_EMAIL: email,
                            CONF_PASSWORD: password,
                            CONF_ACCESS_TOKEN: tokens.get("access_token"),
                            CONF_REFRESH_TOKEN: tokens.get("refresh_token"),
                        },
                    )

        schema = vol.Schema(
            {
                vol.Required(
                    CONF_EMAIL, default=entry.data.get(CONF_EMAIL, "")
                ): str,
                vol.Required(CONF_PASSWORD): PASSWORD_SELECTOR,
            }
        )
        return self.async_show_form(
            step_id="reauth_confirm", data_schema=schema, errors=errors
        )

    # ── 选项 ──────────────────────────────────────────────────────────
    @staticmethod
    @callback
    def async_get_options_flow(
        config_entry: config_entries.ConfigEntry,
    ) -> config_entries.OptionsFlow:
        return RiceCookerOptionsFlow(config_entry)


class RiceCookerOptionsFlow(config_entries.OptionsFlowWithReload):
    """选项：轮询间隔（秒）。选项有变化时由 HA 自动重载配置项。"""

    def __init__(self, config_entry: config_entries.ConfigEntry) -> None:
        self._entry = config_entry

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        if user_input is not None:
            return self.async_create_entry(data=user_input)
        current = self._entry.options.get(
            CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL
        )
        schema = vol.Schema(
            {
                vol.Optional(CONF_SCAN_INTERVAL, default=current): vol.All(
                    vol.Coerce(int), vol.Range(min=60, max=3600)
                )
            }
        )
        return self.async_show_form(step_id="init", data_schema=schema)
