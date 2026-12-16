"""传感器：运行状态、预约时刻、余米量、当前煮法、固件等。"""
from __future__ import annotations

from homeassistant.components.sensor import SensorEntity, SensorStateClass
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import PERCENTAGE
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
            RiceCookerStatusSensor(coordinator),
            RiceCookerReservationSensor(coordinator),
            RiceCookerRemainingRiceSensor(coordinator),
            RiceCookerCourseSensor(coordinator),
            RiceCookerFirmwareSensor(coordinator),
            RiceCookerCurrentFavoriteSensor(coordinator),
            RiceCookerReservationMemorySensor(coordinator, 1),
            RiceCookerReservationMemorySensor(coordinator, 2),
            RiceCookerBurnSuppressionSensor(coordinator),
        ]
    )


class RiceCookerStatusSensor(RiceCookerEntity, SensorEntity):
    """运行状态（待機中/予約中/炊飯中…）。"""

    _attr_name = "运行状态"
    _attr_icon = "mdi:rice"

    def __init__(self, coordinator: RiceCookerCoordinator) -> None:
        super().__init__(coordinator, "status")

    @property
    def native_value(self) -> str | None:
        return (self._status.get("status") or {}).get("name")

    @property
    def extra_state_attributes(self) -> dict:
        st = self._status
        cp = st.get("cookingProperties") or {}
        return {
            "状态ID": (st.get("status") or {}).get("id"),
            "米量(合)": cp.get("volume"),
            "可改预约至": st.get("reservationChangeableTime"),
            "异常": (st.get("errorInfo") or {}).get("deviceErrorMessage")
            if st.get("errorInfo")
            else None,
        }


class RiceCookerReservationSensor(RiceCookerEntity, SensorEntity):
    """预约完成（煮好）时刻，例如 08:30；无预约时为空。"""

    _attr_name = "预约完成时刻"
    _attr_icon = "mdi:clock-outline"

    def __init__(self, coordinator: RiceCookerCoordinator) -> None:
        super().__init__(coordinator, "reservation_time")

    @property
    def native_value(self) -> str | None:
        return self._status.get("time") or None


class RiceCookerRemainingRiceSensor(RiceCookerEntity, SensorEntity):
    """米仓余量百分比。"""

    _attr_name = "余米量"
    _attr_icon = "mdi:gauge"
    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(self, coordinator: RiceCookerCoordinator) -> None:
        super().__init__(coordinator, "remaining_rice")

    @property
    def native_value(self) -> float | None:
        ratio = (self.coordinator.data.get("remaining_rice") or {}).get(
            "remainingAmountRatio"
        )
        return round(ratio, 1) if isinstance(ratio, (int, float)) else None


class RiceCookerCourseSensor(RiceCookerEntity, SensorEntity):
    """当前煮法（如 銀シャリ～ふつう / 5分がゆ）。"""

    _attr_name = "当前煮法"
    _attr_icon = "mdi:pot-steam"

    def __init__(self, coordinator: RiceCookerCoordinator) -> None:
        super().__init__(coordinator, "course")

    @property
    def native_value(self) -> str | None:
        cp = self._status.get("cookingProperties") or {}
        if cp.get("courseName"):
            return cp["courseName"]
        return self.coordinator.how_to_cook_name(
            cp.get("riceTypeId"), cp.get("howToCookId")
        )


class RiceCookerFirmwareSensor(RiceCookerEntity, SensorEntity):
    """固件版本。"""

    _attr_name = "固件版本"
    _attr_icon = "mdi:chip"
    _attr_entity_registry_enabled_default = False

    def __init__(self, coordinator: RiceCookerCoordinator) -> None:
        super().__init__(coordinator, "firmware")

    @property
    def native_value(self) -> str | None:
        return (self.coordinator.data.get("firmware") or {}).get("firmwareVersion")


class RiceCookerCurrentFavoriteSensor(RiceCookerEntity, SensorEntity):
    """当前预设号（云端 favorites.currentFavoriteNo）。"""

    _attr_name = "当前预设"
    _attr_icon = "mdi:star-check"

    def __init__(self, coordinator: RiceCookerCoordinator) -> None:
        super().__init__(coordinator, "current_favorite")

    @property
    def native_value(self) -> str | None:
        cur = self.coordinator.current_favorite()
        if not cur:
            return None
        name = self.coordinator.how_to_cook_name(cur.get("riceTypeId"), cur.get("howToCookId"))
        return f"预设{cur.get('favoriteNo')}（{name or cur.get('howToCookId')}）"

    @property
    def extra_state_attributes(self) -> dict:
        cur = self.coordinator.current_favorite() or {}
        return {
            "预设号": cur.get("favoriteNo"),
            "米量(合)": cur.get("volume"),
            "预约时刻": cur.get("reservationTime"),
            "水量": cur.get("waterVolume"),
        }


class RiceCookerReservationMemorySensor(RiceCookerEntity, SensorEntity):
    """预约记忆时刻（设备侧接口实测持续 502，读不到时显示为空）。"""

    _attr_icon = "mdi:clock-star-four-points"
    _attr_entity_registry_enabled_default = False

    def __init__(self, coordinator: RiceCookerCoordinator, idx: int) -> None:
        super().__init__(coordinator, f"reservation_memory_{idx}")
        self._idx = idx
        self._attr_name = f"预约记忆{idx}"

    @property
    def native_value(self) -> str | None:
        data = self.coordinator.data.get("reservation_memory")
        if not data:
            return None
        return data.get(f"reservationMemoryTime{self._idx}")


class RiceCookerBurnSuppressionSensor(RiceCookerEntity, SensorEntity):
    """防焦糊设定值（与开关实体同源，保留数值视图）。"""

    _attr_name = "防焦糊设定值"
    _attr_icon = "mdi:fire-off"
    _attr_entity_registry_enabled_default = False

    def __init__(self, coordinator: RiceCookerCoordinator) -> None:
        super().__init__(coordinator, "burn_suppression_value")

    @property
    def native_value(self) -> int | None:
        data = self.coordinator.data.get("burn_suppression")
        if not data:
            return None
        return data.get("burnSuppressionValue")
