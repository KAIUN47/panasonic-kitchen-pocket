"""选择器：预设选择、煮法选择（本地待下达选择，不直接调用云端）。"""
from __future__ import annotations

from homeassistant.components.select import SelectEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .coordinator import RiceCookerCoordinator
from .entity import RiceCookerEntity


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback) -> None:
    coordinator: RiceCookerCoordinator = entry.runtime_data
    async_add_entities([FavoriteSelect(coordinator), CourseSelect(coordinator)])


class FavoriteSelect(RiceCookerEntity, SelectEntity):
    """选择预设 1/2/3（供“按预设预约”按钮与 cook 服务默认值使用）。"""

    _attr_name = "预设选择"
    _attr_icon = "mdi:star"

    def __init__(self, coordinator: RiceCookerCoordinator) -> None:
        super().__init__(coordinator, "favorite_select")

    @property
    def options(self) -> list[str]:
        return [f"预设{item.get('favoriteNo')}" for item in self.coordinator.favorite_items()] or ["预设1", "预设2", "预设3"]

    @property
    def current_option(self) -> str | None:
        no = self.coordinator.active_selection()["favorite_no"]
        return f"预设{no}" if no else None

    async def async_select_option(self, option: str) -> None:
        no = int(option.replace("预设", ""))
        self.coordinator.pending["favorite_no"] = no
        # 与 App 的メモリー标签一致：切到哪个预设，就载入它存的煮法/米量/时刻
        for item in self.coordinator.favorite_items():
            if item.get("favoriteNo") == no:
                self.coordinator.pending["how_to_cook_id"] = item.get("howToCookId")
                self.coordinator.pending["rice_type_id"] = item.get("riceTypeId")
                self.coordinator.pending["volume"] = item.get("volume")
                self.coordinator.pending["water_volume"] = item.get("waterVolume")
                if item.get("reservationTime"):
                    self.coordinator.pending["reservation_time"] = item["reservationTime"]
                break
        self.coordinator.async_update_listeners()


class CourseSelect(RiceCookerEntity, SelectEntity):
    """选择煮法（自定义炊饭时使用）。"""

    _attr_name = "煮法选择"
    _attr_icon = "mdi:pot-steam"

    def __init__(self, coordinator: RiceCookerCoordinator) -> None:
        super().__init__(coordinator, "course_select")

    @property
    def options(self) -> list[str]:
        return [name for _, _, name in self.coordinator.course_options()]

    @property
    def current_option(self) -> str | None:
        hid = self.coordinator.active_selection()["how_to_cook_id"]
        for _, h, name in self.coordinator.course_options():
            if h == hid:
                return name
        return None

    async def async_select_option(self, option: str) -> None:
        for rt, h, name in self.coordinator.course_options():
            if name == option:
                self.coordinator.pending["how_to_cook_id"] = h
                self.coordinator.pending["rice_type_id"] = rt
                # 米量随煮法受限（如五分粥仅 0.25 合）：切煮法时把米量收进合法范围
                cur = self.coordinator.pending.get("volume")
                if cur is not None:
                    self.coordinator.pending["volume"] = self.coordinator.clamp_volume(h, float(cur))
                rng = self.coordinator.water_range(h)
                if rng is None:
                    self.coordinator.pending["water_volume"] = 0
                else:
                    wv = self.coordinator.pending.get("water_volume") or 0
                    self.coordinator.pending["water_volume"] = min(max(int(wv), rng[0]), rng[1])
                break
        self.coordinator.async_update_listeners()
