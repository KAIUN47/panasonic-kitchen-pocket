"""开关：防焦糊、推送通知。"""
from __future__ import annotations

from homeassistant.components.switch import SwitchEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .coordinator import RiceCookerCoordinator
from .entity import RiceCookerEntity


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback) -> None:
    coordinator: RiceCookerCoordinator = entry.runtime_data
    async_add_entities([BurnSuppressionSwitch(coordinator), PushSwitch(coordinator), ImmediateCookSwitch(coordinator)])


class BurnSuppressionSwitch(RiceCookerEntity, SwitchEntity):
    """防焦糊（burnSuppressionValue：0=关，非 0=开）。"""

    _attr_name = "防焦糊"
    _attr_icon = "mdi:fire-off"

    def __init__(self, coordinator: RiceCookerCoordinator) -> None:
        super().__init__(coordinator, "burn_suppression")

    @property
    def is_on(self) -> bool | None:
        data = self.coordinator.data.get("burn_suppression")
        if not data:
            return None
        return (data.get("burnSuppressionValue") or 0) != 0

    async def async_turn_on(self, **kwargs) -> None:
        await self.coordinator.api.set_burn_suppression(self.coordinator.appliance_id, 1)
        await self.coordinator.async_request_refresh()

    async def async_turn_off(self, **kwargs) -> None:
        await self.coordinator.api.set_burn_suppression(self.coordinator.appliance_id, 0)
        await self.coordinator.async_request_refresh()


class PushSwitch(RiceCookerEntity, SwitchEntity):
    """KitchenPocket 推送通知开关。"""

    _attr_name = "推送通知"
    _attr_icon = "mdi:bell"

    def __init__(self, coordinator: RiceCookerCoordinator) -> None:
        super().__init__(coordinator, "push")

    @property
    def is_on(self) -> bool | None:
        data = self.coordinator.data.get("push")
        if not data:
            return None
        return bool(data.get("enablePush"))

    async def async_turn_on(self, **kwargs) -> None:
        await self.coordinator.api.set_push(self.coordinator.appliance_id, True)
        await self.coordinator.async_request_refresh()

    async def async_turn_off(self, **kwargs) -> None:
        await self.coordinator.api.set_push(self.coordinator.appliance_id, False)
        await self.coordinator.async_request_refresh()


class ImmediateCookSwitch(RiceCookerEntity, SwitchEntity):
    """立即炊饭开关（本地待下达标志）：开 = 按“开始炊饭”时不指定时刻、
    立即开煮（与 App 里“不指定时刻现在就煮”的勾选一致）；关 = 按预约完成时间煮。"""

    _attr_name = "立即炊饭"
    _attr_icon = "mdi:play-speed"

    def __init__(self, coordinator: RiceCookerCoordinator) -> None:
        super().__init__(coordinator, "immediate_cook")

    @property
    def is_on(self) -> bool:
        return bool(self.coordinator.pending.get("immediate", False))

    async def async_turn_on(self, **kwargs) -> None:
        self.coordinator.pending["immediate"] = True
        self.coordinator.async_update_listeners()

    async def async_turn_off(self, **kwargs) -> None:
        self.coordinator.pending["immediate"] = False
        self.coordinator.async_update_listeners()
