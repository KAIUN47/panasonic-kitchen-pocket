"""按钮：取消预约、刷新状态、开始炊饭。"""
from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .coordinator import RiceCookerCoordinator
from .entity import RiceCookerEntity


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    coordinator: RiceCookerCoordinator = entry.runtime_data
    async_add_entities(
        [
            RiceCookerCancelReservationButton(coordinator),
            RiceCookerRefreshButton(coordinator),
            RiceCookerCookBySelectionButton(coordinator),
        ]
    )


class RiceCookerCancelReservationButton(RiceCookerEntity, ButtonEntity):
    """取消当前预约（已验证可用）。"""

    _attr_name = "取消预约"
    _attr_icon = "mdi:calendar-remove"

    def __init__(self, coordinator: RiceCookerCoordinator) -> None:
        super().__init__(coordinator, "cancel_reservation")

    async def async_press(self) -> None:
        await self.coordinator.api.cancel_reservation(self.coordinator.appliance_id)
        await self.coordinator.async_request_refresh()


class RiceCookerRefreshButton(RiceCookerEntity, ButtonEntity):
    """立即刷新电饭锅状态。"""

    _attr_name = "刷新状态"
    _attr_icon = "mdi:refresh"

    def __init__(self, coordinator: RiceCookerCoordinator) -> None:
        super().__init__(coordinator, "refresh")

    async def async_press(self) -> None:
        await self.coordinator.async_request_refresh()


class RiceCookerCookBySelectionButton(RiceCookerEntity, ButtonEntity):
    """开始炊饭（与官方 App 同一逻辑）：用当前选中的预设槽位 + 煮法 + 米量下达。
    “立即炊饭”开关关着时按预约完成时间煮，开着时立即开煮。
    下达时 registration=True，改过的煮法/米量会像 App 一样写回该预设槽位。"""

    _attr_name = "开始炊饭"
    _attr_icon = "mdi:rice"

    def __init__(self, coordinator: RiceCookerCoordinator) -> None:
        super().__init__(coordinator, "cook_by_selection")

    async def async_press(self) -> None:
        sel = self.coordinator.active_selection()
        needed = ["favorite_no", "rice_type_id", "how_to_cook_id", "volume"]
        if not sel["immediate"]:
            needed.append("reservation_time")
        if not all(sel[key] for key in needed):
            # 界面上还有未知项（例如预设没读到）：不替用户猜，什么都不发
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="selection_incomplete"
            )
        await self.coordinator.async_cook(
            sel["favorite_no"],
            reservation_time=None if sel["immediate"] else sel["reservation_time"],
            rice_type_id=sel["rice_type_id"],
            how_to_cook_id=sel["how_to_cook_id"],
            volume=sel["volume"],
            water_volume=sel["water_volume"],
        )
