"""Binary sensor platform for the Basic-Fit integration."""

from __future__ import annotations

from typing import Any

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.util import dt as dt_util

from . import BasicFitDataUpdateCoordinator
from .clubs import BasicFitClubCoordinator
from .const import DOMAIN
from .entity import BasicFitClubEntity, BasicFitEntity, async_add_club_entities


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the Basic-Fit binary sensors."""
    entry_data = hass.data[DOMAIN][config_entry.entry_id]
    coordinator: BasicFitDataUpdateCoordinator | None = entry_data.get("coordinator")
    if coordinator is not None:
        async_add_entities(
            [BasicFitDebtBinarySensor(coordinator, config_entry.entry_id)]
        )

    club_coordinator: BasicFitClubCoordinator = entry_data["club_coordinator"]
    async_add_club_entities(
        config_entry,
        club_coordinator,
        async_add_entities,
        lambda club_id: [
            ClubOpenBinarySensor(club_coordinator, config_entry.entry_id, club_id)
        ],
    )


class BasicFitDebtBinarySensor(BasicFitEntity, BinarySensorEntity):
    """Reports whether the membership has an outstanding balance."""

    _attr_translation_key = "has_debt"
    _attr_device_class = BinarySensorDeviceClass.PROBLEM
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(
        self, coordinator: BasicFitDataUpdateCoordinator, entry_id: str
    ) -> None:
        """Initialize the binary sensor."""
        super().__init__(coordinator, entry_id, "has_debt")

    @property
    def is_on(self) -> bool | None:
        """Return True if the account has outstanding debt."""
        member = self._member
        if member is None:
            return None
        return bool(getattr(member, "has_debt", None))


class ClubOpenBinarySensor(BasicFitClubEntity, BinarySensorEntity):
    """Reports whether a followed club is open by its published opening hours."""

    _attr_translation_key = "open"
    _attr_icon = "mdi:store-clock"
    # Opening hours can start or end at any minute, such as 06:30.
    _recompute_at_minute = None

    def __init__(
        self, coordinator: BasicFitClubCoordinator, entry_id: str, club_id: str
    ) -> None:
        """Initialize the binary sensor."""
        super().__init__(coordinator, entry_id, club_id, "open")

    @property
    def is_on(self) -> bool | None:
        """Return True while the club's opening hours include the current time."""
        club = self._club
        if club is None:
            return None
        return club.is_open_at(dt_util.now())

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """Return why and until when a club is closed, when Basic-Fit says so."""
        club = self._club
        if club is None:
            return None
        return {
            "closure_type": club.closure_type,
            "reopen_date": club.reopen_date,
        }
