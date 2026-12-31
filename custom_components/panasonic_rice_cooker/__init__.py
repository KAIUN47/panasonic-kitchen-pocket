"""Panasonic 电饭锅 (KitchenPocket) Home Assistant 集成。"""
from __future__ import annotations

import logging

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.helpers import config_validation as cv, entity_registry as er

from .const import DOMAIN
from .coordinator import RiceCookerCoordinator

_LOGGER = logging.getLogger(__name__)

type RiceCookerConfigEntry = ConfigEntry[RiceCookerCoordinator]

PLATFORMS: list[Platform] = [
    Platform.SENSOR,
    Platform.BINARY_SENSOR,
    Platform.BUTTON,
    Platform.SELECT,
    Platform.NUMBER,
    Platform.TIME,
    Platform.SWITCH,
]

# 3.6.0 起移除的实体（未经实机验证，或云端固定报错）：(平台, unique_id 后缀)
_RETIRED_ENTITIES: tuple[tuple[Platform, str], ...] = (
    (Platform.BUTTON, "warm_keeping_off"),
    (Platform.BUTTON, "reheating_on"),
    (Platform.BUTTON, "maintenance"),
    (Platform.SENSOR, "reservation_memory_1"),
    (Platform.SENSOR, "reservation_memory_2"),
)

_TARGET_SCHEMA = {
    vol.Optional("appliance_id"): cv.string,
    vol.Optional("device_id"): cv.string,
}

_COOK_SCHEMA = {
    vol.Optional("favorite_no"): cv.positive_int,
    vol.Optional("rice_type_id"): cv.positive_int,
    vol.Optional("how_to_cook_id"): cv.positive_int,
    vol.Optional("volume"): vol.Coerce(float),
    vol.Optional("water_volume"): cv.positive_int,
    vol.Optional("registration"): cv.boolean,
}


def _coordinator(hass: HomeAssistant, call: ServiceCall) -> RiceCookerCoordinator:
    """按服务的目标参数选协调器：appliance_id / device_id 优先，未指定且只有一台时用那一台。"""
    coordinators: dict[str, RiceCookerCoordinator] = {}
    for entry in hass.config_entries.async_loaded_entries(DOMAIN):
        if isinstance(getattr(entry, "runtime_data", None), RiceCookerCoordinator):
            coordinators[entry.runtime_data.appliance_id] = entry.runtime_data
    if not coordinators:
        raise ValueError("电饭锅集成尚未加载")

    appliance_id = call.data.get("appliance_id")
    if not appliance_id and call.data.get("device_id"):
        from homeassistant.helpers import device_registry as dr

        device = dr.async_get(hass).async_get(call.data["device_id"])
        if device:
            for domain, ident in device.identifiers:
                if domain == DOMAIN:
                    appliance_id = ident
                    break
    if appliance_id:
        if appliance_id in coordinators:
            return coordinators[appliance_id]
        raise ValueError(f"找不到 appliance_id 为 {appliance_id} 的电饭锅")
    if len(coordinators) == 1:
        return next(iter(coordinators.values()))
    raise ValueError("有多台电饭锅，请在服务调用里指定 appliance_id 或 device_id")


def _async_remove_retired_entities(hass: HomeAssistant, appliance_id: str) -> None:
    """从实体注册表清掉旧版本留下、现已移除的实体。"""
    registry = er.async_get(hass)
    for platform, key in _RETIRED_ENTITIES:
        entity_id = registry.async_get_entity_id(platform, DOMAIN, f"{appliance_id}_{key}")
        if entity_id:
            registry.async_remove(entity_id)


async def async_setup_entry(hass: HomeAssistant, entry: RiceCookerConfigEntry) -> bool:
    """从配置项初始化集成。"""
    coordinator = RiceCookerCoordinator(hass, entry)
    entry.runtime_data = coordinator
    await coordinator.async_config_entry_first_refresh()

    _async_remove_retired_entities(hass, coordinator.appliance_id)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    _register_services(hass)
    return True


_SERVICE_NAMES = (
    "cook_reservation", "cook_now", "cancel_reservation", "set_reservation_time",
    "set_remaining_rice",
)


async def async_unload_entry(hass: HomeAssistant, entry: RiceCookerConfigEntry) -> bool:
    """卸载配置项；全部配置项都卸载后注销全局服务。"""
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok:
        remaining = [
            e
            for e in hass.config_entries.async_loaded_entries(DOMAIN)
            if e.entry_id != entry.entry_id
        ]
        if not remaining:
            for name in _SERVICE_NAMES:
                hass.services.async_remove(DOMAIN, name)
    return unload_ok


def _register_services(hass: HomeAssistant) -> None:
    if hass.services.has_service(DOMAIN, "cook_reservation"):
        return

    async def _cook(call: ServiceCall, immediate: bool) -> None:
        c = _coordinator(hass, call)
        d = dict(call.data)
        # 米量随煮法受限（五分粥仅 0.25 合、全粥 0.25/0.5 合、银シャリ 0.5–2.0 合）
        if d.get("how_to_cook_id") and d.get("water_volume") is not None:
            rng = c.water_range(d["how_to_cook_id"])
            if rng is None and int(d["water_volume"]) != 0:
                raise ValueError("该煮法不支持软硬度调整（仅银舍利可调 -3…+3）")
            if rng is not None and not (rng[0] <= int(d["water_volume"]) <= rng[1]):
                raise ValueError(f"软硬度可选范围 {rng[0]}…{rng[1]}（-3 最硬 / 0 普通 / +3 最软）")
        if d.get("how_to_cook_id") and d.get("volume") is not None:
            mn, mx = c.volume_range(d["how_to_cook_id"])
            if not (mn <= float(d["volume"]) <= mx):
                raise ValueError(f"该煮法可选米量为 {mn}–{mx} 合（0.25 步进），{d['volume']} 合不在范围内")
        fav = None
        if d.get("favorite_no"):
            for item in c.favorite_items():
                if item.get("favoriteNo") == d["favorite_no"]:
                    fav = item
                    break
        bowl: dict = {}
        if fav is not None:
            rb = fav.get("riceBowl") or {}
            bowl = {k: rb[k] for k in ("large", "medium", "small") if rb.get(k) is not None}
        await c.api.cook(
                c.appliance_id,
                rice_type_id=d.get("rice_type_id", (fav or {}).get("riceTypeId", 2)),
                how_to_cook_id=d.get("how_to_cook_id", (fav or {}).get("howToCookId", 1)),
                volume=d.get("volume", (fav or {}).get("volume", 0.5)),
                water_volume=d.get("water_volume", (fav or {}).get("waterVolume") or 0),
                reservation_time=None if immediate else d.get("reservation_time"),
                registration=d.get("registration", True),
                favorite_no=d.get("favorite_no"),
                rice_bowl=bowl,
                rice_brand_id=(fav or {}).get("riceBrandId"),
        )
        await c.async_request_refresh()

    async def cook_reservation(call: ServiceCall) -> None:
        await _cook(call, immediate=False)

    async def cook_now(call: ServiceCall) -> None:
        """立即炊饭：会真的开始煮饭，仅供用户明确需要时调用。"""
        await _cook(call, immediate=True)

    async def cancel_reservation(call: ServiceCall) -> None:
        c = _coordinator(hass, call)
        await c.api.cancel_reservation(c.appliance_id)
        await c.async_request_refresh()

    async def set_reservation_time(call: ServiceCall) -> None:
        c = _coordinator(hass, call)
        await c.api.set_reservation_finish(c.appliance_id, call.data["reservation_time"])
        await c.async_request_refresh()

    async def set_remaining_rice(call: ServiceCall) -> None:
        c = _coordinator(hass, call)
        await c.api.set_remaining_rice(c.appliance_id, call.data["remaining_amount"])
        await c.async_request_refresh()

    hass.services.async_register(DOMAIN, "cook_reservation", cook_reservation,
                                 schema=vol.Schema({**_COOK_SCHEMA, **_TARGET_SCHEMA, vol.Required("reservation_time"): cv.string}))
    hass.services.async_register(DOMAIN, "cook_now", cook_now, schema=vol.Schema({**_COOK_SCHEMA, **_TARGET_SCHEMA}))
    hass.services.async_register(DOMAIN, "cancel_reservation", cancel_reservation,
                                 schema=vol.Schema(_TARGET_SCHEMA))
    hass.services.async_register(DOMAIN, "set_reservation_time", set_reservation_time,
                                 schema=vol.Schema({**_TARGET_SCHEMA, vol.Required("reservation_time"): cv.string}))
    hass.services.async_register(DOMAIN, "set_remaining_rice", set_remaining_rice,
                                 schema=vol.Schema({**_TARGET_SCHEMA, vol.Required("remaining_amount"): cv.positive_int}))
