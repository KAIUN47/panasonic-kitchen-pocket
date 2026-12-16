"""二元传感器：缺米、缺水、童锁、是否预约中。"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
    BinarySensorEntityDescription,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN, RC_STATUS_RESERVED
from .coordinator import RiceCookerCoordinator
from .entity import RiceCookerEntity


@dataclass(frozen=True, kw_only=True)
class RcBinaryDescription(BinarySensorEntityDescription):
    value_fn: Callable[[dict], bool | None]


DESCRIPTIONS: tuple[RcBinaryDescription, ...] = (
    RcBinaryDescription(
        key="not_enough_rice",
        name="缺米",
        icon="mdi:rice",
        device_class=BinarySensorDeviceClass.PROBLEM,
        value_fn=lambda s: s.get("notEnoughRice"),
    ),
    RcBinaryDescription(
        key="not_enough_water",
        name="缺水",
        icon="mdi:water-alert",
        device_class=BinarySensorDeviceClass.PROBLEM,
        value_fn=lambda s: s.get("notEnoughWater"),
    ),
    RcBinaryDescription(
        key="child_lock",
        name="童锁",
        icon="mdi:lock",
        value_fn=lambda s: s.get("isChildLock"),
    ),
    RcBinaryDescription(
        key="reserved",
        name="预约中",
        icon="mdi:calendar-clock",
        value_fn=lambda s: (s.get("status") or {}).get("id") == RC_STATUS_RESERVED,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    coordinator: RiceCookerCoordinator = entry.runtime_data
    async_add_entities(RiceCookerBinarySensor(coordinator, d) for d in DESCRIPTIONS)


class RiceCookerBinarySensor(RiceCookerEntity, BinarySensorEntity):
    entity_description: RcBinaryDescription

    def __init__(
        self, coordinator: RiceCookerCoordinator, description: RcBinaryDescription
    ) -> None:
        super().__init__(coordinator, description.key)
        self.entity_description = description

    @property
    def is_on(self) -> bool | None:
        return self.entity_description.value_fn(self._status)
