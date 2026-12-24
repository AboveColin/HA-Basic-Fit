"""Base entity for the Basic-Fit integration."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from datetime import datetime

from basicfit import Club
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import callback
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity import Entity
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.event import async_track_time_change
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from . import BasicFitDataUpdateCoordinator
from .clubs import BasicFitClubCoordinator, club_device_identifier
from .const import DOMAIN, MANUFACTURER
from .invoices import BasicFitInvoiceCoordinator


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


class BasicFitInvoiceEntity(CoordinatorEntity[BasicFitInvoiceCoordinator]):
    """Base entity for the invoices, on the membership device."""

    _attr_has_entity_name = True

    def __init__(
        self, coordinator: BasicFitInvoiceCoordinator, entry_id: str, key: str
    ) -> None:
        """Initialize the entity."""
        super().__init__(coordinator)
        self._entry_id = entry_id
        self._attr_unique_id = f"{entry_id}_{key}"
        # BasicFitEntity describes this device.
        self._attr_device_info = DeviceInfo(identifiers={(DOMAIN, entry_id)})

    @property
    def available(self) -> bool:
        """Return True once the invoices were fetched.

        An invoice does not change, so a later failed update keeps the list.
        """
        return self.coordinator.data is not None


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


@callback
def async_add_club_entities(
    entry: ConfigEntry,
    coordinator: BasicFitClubCoordinator,
    async_add_entities: AddEntitiesCallback,
    entities_for_club: Callable[[str], Iterable[Entity]],
) -> None:
    """Add entities for every followed club, now and whenever a club is added.

    A change of the followed clubs updates the coordinator instead of reloading
    the entry, so the entities of the other clubs stay available.
    """
    clubs_with_entities: set[str] = set()

    @callback
    def add_entities_for_new_clubs() -> None:
        # A club that is no longer followed lost its entities with its device.
        clubs_with_entities.intersection_update(coordinator.club_ids)
        new_club_ids = [
            club_id
            for club_id in coordinator.club_ids
            if club_id not in clubs_with_entities
        ]
        if not new_club_ids:
            return
        clubs_with_entities.update(new_club_ids)
        async_add_entities(
            entity for club_id in new_club_ids for entity in entities_for_club(club_id)
        )

    add_entities_for_new_clubs()
    entry.async_on_unload(coordinator.async_add_listener(add_entities_for_new_clubs))
