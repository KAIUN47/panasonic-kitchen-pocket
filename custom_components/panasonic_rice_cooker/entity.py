"""电饭锅实体基类。"""
from __future__ import annotations

from homeassistant.helpers.entity import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import RiceCookerCoordinator


class RiceCookerEntity(CoordinatorEntity[RiceCookerCoordinator]):
    """所有电饭锅实体的基类（统一 device_info）。"""

    _attr_has_entity_name = True

    def __init__(self, coordinator: RiceCookerCoordinator, key: str) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.appliance_id}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, coordinator.appliance_id)},
            name=f"Panasonic 电饭锅 ({coordinator.product_code})",
            manufacturer="Panasonic",
            model=coordinator.product_code,
        )

    @property
    def _status(self) -> dict:
        return self.coordinator.data.get("status", {}) or {}
