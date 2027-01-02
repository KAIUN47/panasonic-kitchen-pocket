"""数字：米量（本地待下达选择）。"""
from __future__ import annotations

from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .coordinator import RiceCookerCoordinator
from .entity import RiceCookerEntity


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback) -> None:
    coordinator: RiceCookerCoordinator = entry.runtime_data
    async_add_entities([VolumeNumber(coordinator), RiceCookerHardnessNumber(coordinator), RiceCookerRemainingRiceNumber(coordinator)])


class VolumeNumber(RiceCookerEntity, NumberEntity):
    """待下达的米量（合），0.25 步进。"""

    _attr_name = "米量选择"
    _attr_icon = "mdi:cup"
    _attr_native_step = 0.25
    _attr_mode = NumberMode.SLIDER

    def __init__(self, coordinator: RiceCookerCoordinator) -> None:
        super().__init__(coordinator, "volume_select")

    def _range(self) -> tuple[float, float]:
        sel = self.coordinator.active_selection()
        return self.coordinator.volume_range(sel["how_to_cook_id"]) or (0.25, 2.0)

    @property
    def native_min_value(self) -> float:
        return self._range()[0]

    @property
    def native_max_value(self) -> float:
        return self._range()[1]

    @property
    def native_value(self) -> float | None:
        return self.coordinator.active_selection()["volume"]

    async def async_set_native_value(self, value: float) -> None:
        sel = self.coordinator.active_selection()
        self.coordinator.pending["volume"] = self.coordinator.clamp_volume(sel["how_to_cook_id"], float(value))
        self.coordinator.async_update_listeners()


class RiceCookerHardnessNumber(RiceCookerEntity, NumberEntity):
    """软硬度调整（官方 App 银舍利界面的やわらか↔かため滑杆，实质是炊饭
    请求的 waterVolume 水量微调）：-3 最硬 … 0 普通 … +3 最软，共 7 档。
    仅银舍利煮法支持（其他煮法范围为空、固定 0）。跟随待下达选择，
    按“开始炊饭”时随单下达，并写回所用预设槽位（与 App 一致）。"""

    _attr_name = "软硬度调整"
    _attr_icon = "mdi:water"
    _attr_native_step = 1
    _attr_mode = NumberMode.SLIDER

    def __init__(self, coordinator: RiceCookerCoordinator) -> None:
        super().__init__(coordinator, "hardness_select")

    def _range(self) -> tuple[int, int]:
        sel = self.coordinator.active_selection()
        return self.coordinator.water_range(sel["how_to_cook_id"]) or (0, 0)

    @property
    def native_min_value(self) -> float:
        return float(self._range()[0])

    @property
    def native_max_value(self) -> float:
        return float(self._range()[1])

    @property
    def native_value(self) -> float | None:
        water = self.coordinator.active_selection()["water_volume"]
        return None if water is None else float(water)

    async def async_set_native_value(self, value: float) -> None:
        rng = self._range()
        self.coordinator.pending["water_volume"] = min(max(int(value), rng[0]), rng[1])
        self.coordinator.async_update_listeners()


class RiceCookerRemainingRiceNumber(RiceCookerEntity, NumberEntity):
    """余米量手动设定（%）：米柜传感器读数不准时手动校正，写入即生效。
    云端单位为克（满柜 2000g），实体按百分比换算（1% = 20g）。"""

    _attr_name = "余米量设定"
    _attr_icon = "mdi:rice"
    _attr_native_min_value = 0
    _attr_native_max_value = 100
    _attr_native_step = 1
    _attr_native_unit_of_measurement = "%"
    _attr_mode = NumberMode.SLIDER

    def __init__(self, coordinator: RiceCookerCoordinator) -> None:
        super().__init__(coordinator, "remaining_rice_set")

    @property
    def native_value(self) -> float | None:
        rem = self.coordinator.data.get("remaining_rice") or {}
        ratio = rem.get("remainingAmountRatio")
        return float(ratio) if ratio is not None else None

    async def async_set_native_value(self, value: float) -> None:
        grams = int(round(float(value) * 20))
        await self.coordinator.api.set_remaining_rice(self.coordinator.appliance_id, grams)
        await self.coordinator.async_request_refresh()
