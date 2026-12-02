"""Base entity for the Basic-Fit integration."""

from __future__ import annotations

from datetime import datetime

from basicfit import Club
from homeassistant.core import callback
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.event import async_track_time_change
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from . import BasicFitDataUpdateCoordinator
from .clubs import BasicFitClubCoordinator, club_device_identifier
from .const import DOMAIN, MANUFACTURER


class BasicFitEntity(CoordinatorEntity[BasicFitDataUpdateCoordinator]):
    """Base entity tying platform entities to the membership device."""

    _attr_has_entity_name = True

    def __init__(
        self, coordinator: BasicFitDataUpdateCoordinator, entry_id: str, key: str
    ) -> None:
        """Initialize the entity."""
        super().__init__(coordinator)
        self._entry_id = entry_id
        self._key = key
        self._attr_unique_id = f"{entry_id}_{key}"

    @property
    def _member(self):
        """Return the current membership summary (may be ``None``)."""
        return (self.coordinator.data or {}).get("member")

    @property
    def device_info(self) -> DeviceInfo:
        """Return the device that all Basic-Fit entities hang off."""
        member = self._member
        return DeviceInfo(
            identifiers={(DOMAIN, self._entry_id)},
            name="Basic-Fit",
            manufacturer=MANUFACTURER,
            model=getattr(member, "membership_type", None) or "Membership",
        )

    @property
    def available(self) -> bool:
        """Return if the entity is available."""
        return self.coordinator.last_update_success


class BasicFitClubEntity(CoordinatorEntity[BasicFitClubCoordinator]):
    """Base entity for one followed club, recomputed from the clock.

    The club data changes rarely; the state depends on the current time, so
    the scheduled recompute needs no API call. By default it runs at the top
    of every hour; ``None`` runs it every minute.
    """

    _attr_has_entity_name = True
    _recompute_at_minute: int | None = 0

    def __init__(
        self,
        coordinator: BasicFitClubCoordinator,
        entry_id: str,
        club_id: str,
        key: str,
    ) -> None:
        """Initialize the entity."""
        super().__init__(coordinator)
        self._club_id = club_id
        self._attr_unique_id = f"{entry_id}_club_{club_id}_{key}"

    @property
    def _club(self) -> Club | None:
        """Return the followed club, or None when Basic-Fit did not return it."""
        return (self.coordinator.data or {}).get(self._club_id)

    @property
    def device_info(self) -> DeviceInfo:
        """Return the device of the followed club."""
        club = self._club
        return DeviceInfo(
            identifiers={club_device_identifier(self._club_id)},
            name=(club.name if club else None) or f"Basic-Fit club {self._club_id}",
            manufacturer=MANUFACTURER,
            model="Club",
            entry_type=DeviceEntryType.SERVICE,
        )

    @property
    def available(self) -> bool:
        """Return True when the club data was fetched."""
        return self.coordinator.last_update_success and self._club is not None

    async def async_added_to_hass(self) -> None:
        """Start the scheduled state recompute."""
        await super().async_added_to_hass()
        self.async_on_remove(
            async_track_time_change(
                self.hass,
                self._async_recompute_state,
                minute=self._recompute_at_minute,
                second=0,
            )
        )

    @callback
    def _async_recompute_state(self, now: datetime) -> None:
        """Write the state for the current time."""
        self.async_write_ha_state()
