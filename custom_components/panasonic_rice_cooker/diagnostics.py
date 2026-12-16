"""一键诊断导出：脱敏后给出配置、状态摘要与版本信息，方便报问题时附带。"""
from __future__ import annotations

from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_EMAIL, CONF_PASSWORD
from homeassistant.core import HomeAssistant

from .const import CONF_ACCESS_TOKEN, CONF_APPLIANCE_ID, CONF_REFRESH_TOKEN
from .coordinator import RiceCookerCoordinator

TO_REDACT = {
    CONF_PASSWORD,
    CONF_EMAIL,
    CONF_ACCESS_TOKEN,
    CONF_REFRESH_TOKEN,
    CONF_APPLIANCE_ID,
    "applianceId",
}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: ConfigEntry
) -> dict[str, Any]:
    coordinator: RiceCookerCoordinator = entry.runtime_data
    data = coordinator.data or {}
    status = data.get("status") or {}
    return async_redact_data(
        {
            "entry": {
                "title": entry.title,
                "data": dict(entry.data),
                "options": dict(entry.options),
            },
            "device": {
                "product_code": coordinator.product_code,
                "appliance_id": coordinator.appliance_id,
                "app_version_in_use": coordinator.api.app_version,
            },
            "status_summary": {
                "status": status.get("status"),
                "cooking_properties": status.get("cookingProperties"),
                "remaining_rice": data.get("remaining_rice"),
                "firmware": data.get("firmware"),
            },
        },
        TO_REDACT,
    )
