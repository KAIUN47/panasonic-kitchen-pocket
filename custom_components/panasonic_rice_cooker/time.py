"""时间：预约完成时刻。

有预约时：改它 = 调用 set_reservation_finish 修改现有预约（实测可用，
但写操作后设备有数分钟忙窗口，api 层已做 409 退避重试）。
无预约时：它保存待下达的预约时刻，供“按当前选择预约”按钮使用。
"""
from __future__ import annotations

from datetime import time as dt_time

from homeassistant.components.time import TimeEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN, RC_STATUS_RESERVED
from .coordinator import RiceCookerCoordinator
from .entity import RiceCookerEntity


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback) -> None:
    coordinator: RiceCookerCoordinator = entry.runtime_data
    async_add_entities([ReservationTimeEntity(coordinator)])


def _parse_hm(value: str | None) -> dt_time | None:
    if not value:
        return None
    try:
        h, m = value.split(":")[:2]
        return dt_time(int(h), int(m))
    except Exception:  # noqa: BLE001
        return None


class ReservationTimeEntity(RiceCookerEntity, TimeEntity):
    _attr_name = "预约完成时间"
    _attr_icon = "mdi:clock-outline"

    def __init__(self, coordinator: RiceCookerCoordinator) -> None:
        super().__init__(coordinator, "reservation_time_set")

    @property
    def native_value(self) -> dt_time | None:
        if (self._status.get("status") or {}).get("id") == RC_STATUS_RESERVED:
            return _parse_hm(self._status.get("time"))
        return _parse_hm(self.coordinator.pending.get("reservation_time")) or dt_time(8, 30)

    async def async_set_value(self, value: dt_time) -> None:
        hm = value.strftime("%H:%M")
        if (self._status.get("status") or {}).get("id") == RC_STATUS_RESERVED:
            await self.coordinator.api.set_reservation_finish(self.coordinator.appliance_id, hm)
            await self.coordinator.async_request_refresh()
        else:
            self.coordinator.pending["reservation_time"] = hm
            self.coordinator.async_update_listeners()
