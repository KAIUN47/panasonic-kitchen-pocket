"""按钮：取消预约、刷新状态。"""
from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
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
            RiceCookerWarmKeepingOffButton(coordinator),
            RiceCookerReheatingButton(coordinator),
            RiceCookerMaintenanceButton(coordinator),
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
        c = self.coordinator
        sel = c.active_selection()
        fav = sel["favorite"] or {}
        rb = fav.get("riceBowl") or {}
        bowl = {k: rb[k] for k in ("large", "medium", "small") if rb.get(k) is not None}
        await c.api.cook(
                c.appliance_id,
                rice_type_id=sel["rice_type_id"],
                how_to_cook_id=sel["how_to_cook_id"],
                volume=sel["volume"],
                water_volume=sel["water_volume"],
                reservation_time=None if sel["immediate"] else sel["reservation_time"],
                registration=True,
                favorite_no=sel["favorite_no"],
                rice_bowl=bowl,
                rice_brand_id=fav.get("riceBrandId"),
        )
        await c.async_request_refresh()


class RiceCookerWarmKeepingOffButton(RiceCookerEntity, ButtonEntity):
    """关闭保温（未做实机测试；SR-AX1 本无保温功能）。"""

    _attr_name = "关闭保温"
    _attr_icon = "mdi:thermometer-off"

    def __init__(self, coordinator: RiceCookerCoordinator) -> None:
        super().__init__(coordinator, "warm_keeping_off")

    async def async_press(self) -> None:
        await self.coordinator.api.warm_keeping_off(self.coordinator.appliance_id)
        await self.coordinator.async_request_refresh()


class RiceCookerReheatingButton(RiceCookerEntity, ButtonEntity):
    """开始再加热（物理动作，未做实机测试，慎用）。"""

    _attr_name = "再加热"
    _attr_icon = "mdi:fire"

    def __init__(self, coordinator: RiceCookerCoordinator) -> None:
        super().__init__(coordinator, "reheating_on")

    async def async_press(self) -> None:
        await self.coordinator.api.reheating_on(self.coordinator.appliance_id)
        await self.coordinator.async_request_refresh()


class RiceCookerMaintenanceButton(RiceCookerEntity, ButtonEntity):
    """保养动作（物理动作，未做实机测试，慎用）。"""

    _attr_name = "保养"
    _attr_icon = "mdi:wrench"

    def __init__(self, coordinator: RiceCookerCoordinator) -> None:
        super().__init__(coordinator, "maintenance")

    async def async_press(self) -> None:
        await self.coordinator.api.maintenance(self.coordinator.appliance_id)
        await self.coordinator.async_request_refresh()
