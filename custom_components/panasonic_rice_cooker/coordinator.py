"""数据协调器：自动维护 token 并周期性拉取电饭锅状态。"""
from __future__ import annotations

import logging
from datetime import timedelta

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_EMAIL, CONF_PASSWORD
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.aiohttp_client import async_create_clientsession
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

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


class RiceCookerCoordinator(DataUpdateCoordinator):
    """拉取电饭锅运行状态、余米量、固件等。"""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.entry = entry
        self.appliance_id: str = entry.data[CONF_APPLIANCE_ID]
        self.product_code: str = entry.data.get(CONF_PRODUCT_CODE, "SR-AX1")
        # 每个配置项一个独立会话：登录 cookie 不进共享 cookie jar，多账号互不串。
        # 在 async_setup_entry 内创建，配置项卸载时由 HA 自动释放。
        self.api = RiceCookerApi(
            async_create_clientsession(hass),
            access_token=entry.data.get(CONF_ACCESS_TOKEN),
            refresh_token=entry.data.get(CONF_REFRESH_TOKEN),
        )
        self._cooking_props: dict | None = None
        # 待下达的选择（由 select/number/time 实体写入，供“按当前选择预约”按钮与服务默认值使用）
        self.pending: dict = {}
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=timedelta(
                seconds=int(entry.options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL))
            ),
        )

    async def _ensure_token(self) -> None:
        """确保有可用 token：优先刷新，失败则用账号密码重新登录，并持久化。"""
        if not self.api.is_token_expiring():
            return

        refreshed = await self.api.refresh()
        if not refreshed:
            _LOGGER.info("刷新 token 失败，尝试用账号密码重新登录")
            email = self.entry.data.get(CONF_EMAIL)
            password = self.entry.data.get(CONF_PASSWORD)
            if not email or not password:
                raise ConfigEntryAuthFailed("token 失效且无账号密码可重新登录")
            try:
                tokens = await api_mod.login(self.api.session, email, password)
            except PanasonicAuthError as err:
                # 密码重登都失败（如用户改了账号密码）：触发 HA 的 reauth 提示
                raise ConfigEntryAuthFailed(f"重新登录失败：{err}") from err
            self.api.set_tokens(tokens.get("access_token"), tokens.get("refresh_token"))

        # 持久化新 token。这里只写 entry.data，不能触发重载，否则 self.pending
        # 里用户选好的煮法/米量/时刻会丢（所以本集成不注册 update listener）。
        new_data = dict(self.entry.data)
        new_data[CONF_ACCESS_TOKEN] = self.api.access_token
        if self.api.refresh_token:
            new_data[CONF_REFRESH_TOKEN] = self.api.refresh_token
        self.hass.config_entries.async_update_entry(self.entry, data=new_data)

    async def _async_update_data(self) -> dict:
        # 每 24 小时自动跟一次 App 商店版本（内部有节流，失败不影响主流程）
        await self.api.refresh_app_version()
        await self._ensure_token()
        try:
            status = await self.api.operation_status(self.appliance_id)
            remaining = await self.api.remaining_rice(self.appliance_id)
            firmware = await self.api.firmware(self.appliance_id)
            # 炊饭选项成功取到一次即缓存（失败则下轮再试），用于把
            # howToCookId/riceTypeId 映射成名称
            if self._cooking_props is None:
                try:
                    self._cooking_props = await self.api.cooking_properties(
                        self.appliance_id
                    )
                except PanasonicApiError as err:
                    _LOGGER.debug("读取炊饭选项失败，下次轮询重试: %s", err)
        except PanasonicAuthError as err:
            raise ConfigEntryAuthFailed(f"鉴权失败：{err}") from err
        except PanasonicApiError as err:
            raise UpdateFailed(f"接口错误：{err}") from err

        # 扩展读取：逐个容错，失败置 None
        extras: dict = {}
        for key, fn in (
            ("favorites", self.api.favorites),
            ("burn_suppression", self.api.burn_suppression),
            ("sequence_tuneup", self.api.sequence_tuneup),
            ("push", self.api.push_settings),
            ("rice_brand_history", self.api.rice_brand_history),
        ):
            try:
                extras[key] = await fn(self.appliance_id)
            except Exception:  # noqa: BLE001
                extras[key] = None

        return {
            "status": status,
            "remaining_rice": remaining,
            "firmware": firmware,
            "cooking_properties": self._cooking_props or {},
            "appliance_id": self.appliance_id,
            "product_code": self.product_code,
            **extras,
        }

    # 便捷映射：id -> 名称
    def how_to_cook_name(self, rice_type_id, how_to_cook_id) -> str | None:
        for rt in (self._cooking_props or {}).get("riceTypes", []):
            if rt.get("id") == rice_type_id:
                for h in rt.get("howToCooks", []):
                    if h.get("id") == how_to_cook_id:
                        return h.get("name")
        return None

    # ── 便捷取值 ──────────────────────────────────────────────────────
    def favorite_items(self) -> list[dict]:
        fav = self.data.get("favorites") or {}
        return fav.get("favorites", []) or []

    def current_favorite(self) -> dict | None:
        fav = self.data.get("favorites") or {}
        cur = fav.get("currentFavoriteNo")
        for item in self.favorite_items():
            if item.get("favoriteNo") == cur:
                return item
        return None

    def course_options(self) -> list[tuple[int, int, str]]:
        """(rice_type_id, how_to_cook_id, name) 全煮法列表。"""
        out: list[tuple[int, int, str]] = []
        for rt in (self.data.get("cooking_properties") or {}).get("riceTypes", []):
            for h in rt.get("howToCooks", []):
                out.append((rt.get("id"), h.get("id"), h.get("name")))
        return out

    # ── 煮法/米量约束（与官方 App 一致：可选米量随煮法变化） ──────────
    def course_info(self, how_to_cook_id) -> dict | None:
        for rt in (self.data.get("cooking_properties") or {}).get("riceTypes", []):
            for h in rt.get("howToCooks", []):
                if h.get("id") == how_to_cook_id:
                    return {**h, "_rice_type_id": rt.get("id")}
        return None

    def volume_range(self, how_to_cook_id) -> tuple[float, float]:
        info = self.course_info(how_to_cook_id)
        if not info:
            return 0.25, 2.0
        return float(info.get("riceVolumeMin") or 0.25), float(info.get("riceVolumeMax") or 2.0)

    def clamp_volume(self, how_to_cook_id, volume: float) -> float:
        mn, mx = self.volume_range(how_to_cook_id)
        v = min(max(float(volume), mn), mx)
        return round(round(v / 0.25) * 0.25, 2)

    def active_selection(self) -> dict:
        """解析当前待下达选择：优先 pending，其次当前预设，再次当前状态。"""
        p = self.pending
        fav = None
        fav_no = p.get("favorite_no")
        if fav_no:
            for item in self.favorite_items():
                if item.get("favoriteNo") == fav_no:
                    fav = item
                    break
        if fav is None:
            fav = self.current_favorite()
        cp = (self.data.get("status") or {}).get("cookingProperties") or {}
        how = p.get("how_to_cook_id") or (fav or {}).get("howToCookId") or cp.get("howToCookId") or 1
        volume = p.get("volume")
        if volume is None:
            volume = (fav or {}).get("volume") or cp.get("volume") or 0.5
        volume = self.clamp_volume(how, float(volume))
        return {
            "favorite_no": (fav or {}).get("favoriteNo") or fav_no or 3,
            "favorite": fav,
            "rice_type_id": p.get("rice_type_id") or (fav or {}).get("riceTypeId") or cp.get("riceTypeId") or 2,
            "how_to_cook_id": how,
            "volume": volume,
            "water_volume": self._resolve_water(how, p, fav, cp),
            "reservation_time": p.get("reservation_time") or (fav or {}).get("reservationTime") or "08:30",
            "immediate": bool(p.get("immediate", False)),
        }

    def water_range(self, how_to_cook_id) -> tuple[int, int] | None:
        info = self.course_info(how_to_cook_id)
        if not info or info.get("waterVolumeMin") is None or info.get("waterVolumeMax") is None:
            return None
        return int(info["waterVolumeMin"]), int(info["waterVolumeMax"])

    def _resolve_water(self, how, p, fav, cp) -> int:
        rng = self.water_range(how)
        if rng is None:
            return 0
        v = p.get("water_volume")
        if v is None:
            v = (fav or {}).get("waterVolume")
        if v is None:
            v = cp.get("waterVolume")
        if v is None:
            v = 0
        return min(max(int(v), rng[0]), rng[1])
