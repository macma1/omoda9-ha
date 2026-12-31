"""Covers for the trunk, windows, and sunroof.

Read-only vehicle states are combined with their open/close buttons as native covers.
The four windows remain available as individual binary sensors; the window cover is
the aggregate control. Window ventilation and sunroof tilt remain separate buttons
because neither maps to a normal open/close action. Every cover action controls the car.
"""
from __future__ import annotations

from homeassistant.components.cover import (
    ENTITY_ID_FORMAT,
    CoverDeviceClass,
    CoverEntity,
    CoverEntityFeature,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity

from .const import DOMAIN
from .entity import Omoda9Entity, Omoda9OptimisticMixin, field_on


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, add: AddEntitiesCallback) -> None:
    coord = hass.data[DOMAIN][entry.entry_id]
    add([
        Omoda9Cover(coord, "Omoda9 Baule", "baule", ["trunkDoor"],
                    "baule_apri", "baule_chiudi", CoverDeviceClass.DOOR, "mdi:car-back"),
        Omoda9Cover(coord, "Omoda9 Finestrini", "finestrini",
                    ["frontLeftWindowState", "frontRightWindowState",
                     "backLeftWindowState", "backRightWindowState"],
                    "finestrini_apri", "finestrini_chiudi", CoverDeviceClass.WINDOW, "mdi:car-door"),
        Omoda9Cover(coord, "Omoda9 Tetto", "tetto", ["sunroofState"],
                    "tetto_apri", "tetto_chiudi", CoverDeviceClass.SHADE, "mdi:car-select",
                    movement_key="sunroofMoveState"),
    ])


class Omoda9Cover(Omoda9OptimisticMixin, Omoda9Entity, CoverEntity, RestoreEntity):
    """Motorised cover; open when any associated state reports it is not closed.

    The car reports its live state over MQTT while awake. After a command, show the
    requested state optimistically and restore the last known state after HA restarts.
    """

    _attr_supported_features = CoverEntityFeature.OPEN | CoverEntityFeature.CLOSE

    def __init__(
        self, coord, name, suffix, keys, open_cmd, close_cmd, dclass, icon,
        movement_key: str | None = None,
    ) -> None:
        super().__init__(coord, name, suffix, entity_id_format=ENTITY_ID_FORMAT)
        self._keys = keys
        self._movement_key = movement_key
        self._opt_keys = tuple(keys) + ((movement_key,) if movement_key else ())
        self._open_cmd = open_cmd
        self._close_cmd = close_cmd
        self._attr_device_class = dclass
        self._attr_icon = icon
        self._restored: bool | None = None  # True = chiuso

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        last = await self.async_get_last_state()
        if last is not None and last.state in ("open", "closed"):
            self._restored = last.state == "closed"

    def _live_closed(self) -> bool | None:
        fields = self.coordinator.data.get("fields", {})
        if self._movement_key is not None:
            movement_closed = self._movement_closed(fields.get(self._movement_key))
            if movement_closed is not None:
                # An explicit open state from the regular sunroof field wins over a
                # potentially stale "closed" movement report.
                if movement_closed and any(field_on(fields.get(key)) is True for key in self._keys):
                    return False
                return movement_closed

        states = [field_on(fields.get(k)) for k in self._keys]
        if all(s is None for s in states):
            return None
        return not any(states)

    @staticmethod
    def _movement_closed(value) -> bool | None:
        if value is None:
            return None
        try:
            numeric = float(str(value).strip())
        except (TypeError, ValueError):
            return None
        if not numeric.is_integer():
            return None

        code = str(int(numeric))
        if code == "2":
            return True
        if code in {"1", "3", "4", "8"}:
            return False
        return None

    @property
    def is_closed(self) -> bool | None:
        if self._opt_value is not None:
            return self._opt_value  # True = chiuso
        live = self._live_closed()
        return live if live is not None else self._restored

    async def async_open_cover(self, **kwargs) -> None:
        await self._run_command(self._open_cmd, False)  # non chiuso = aperto

    async def async_close_cover(self, **kwargs) -> None:
        await self._run_command(self._close_cmd, True)
