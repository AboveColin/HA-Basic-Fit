"""Followed clubs: fetching, searching and home-club resolution."""

from __future__ import annotations

import logging
from datetime import timedelta

from basicfit import BasicFitContentClient, Club, Member
from basicfit.exceptions import BasicFitError
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .const import CONF_CLUBS, CONF_ENTRY_TYPE, DOMAIN, ENTRY_TYPE_CLUBS

_LOGGER = logging.getLogger(__name__)

# The busyness profile is a typical week, not live data, so a slow refresh is
# enough. Entities recompute their state every hour without calling the API.
CLUB_SCAN_INTERVAL = timedelta(hours=6)

# The library caps one search page at 50 clubs.
CLUB_SEARCH_LIMIT = 50


def is_club_only_entry(entry: ConfigEntry) -> bool:
    """Return True for an entry that follows clubs without a Basic-Fit account."""
    return entry.data.get(CONF_ENTRY_TYPE) == ENTRY_TYPE_CLUBS


def followed_club_ids(entry: ConfigEntry) -> list[str]:
    """Return the club ids the entry follows, in the order the user chose."""
    return list(entry.options.get(CONF_CLUBS) or [])


def club_device_identifier(club_id: str) -> tuple[str, str]:
    """Return the device-registry identifier of a followed club."""
    return (DOMAIN, f"club_{club_id}")


def club_label(club: Club) -> str:
    """Return the "name, city" label used in club pickers."""
    name = club.name or club.display_name or club.club_id or ""
    return f"{name}, {club.city}" if club.city else name


def content_client(hass: HomeAssistant) -> BasicFitContentClient:
    """Return a client for Basic-Fit's public club data on HA's shared session."""
    return BasicFitContentClient(session=async_get_clientsession(hass))


async def async_search_clubs(hass: HomeAssistant, search: str) -> list[Club]:
    """Return clubs matching a city, name or postcode that have a club id."""
    clubs = await content_client(hass).search_clubs(search, limit=CLUB_SEARCH_LIMIT)
    return [club for club in clubs if club.club_id]


async def async_resolve_home_club(hass: HomeAssistant, member: Member) -> Club | None:
    """Return the member's home club, trying its id first and then its name."""
    client = content_client(hass)
    references = (
        getattr(member, "home_club_id", None),
        getattr(member, "home_club", None),
    )
    for reference in references:
        if not reference:
            continue
        club = await client.resolve_club(str(reference))
        if club is not None and club.club_id:
            return club
    return None


def is_unfollowed_club_device(entry: ConfigEntry, device: dr.DeviceEntry) -> bool:
    """Return True for a club device whose club the entry no longer follows."""
    club_identifiers = {
        identifier
        for identifier in device.identifiers
        if identifier[0] == DOMAIN and identifier[1].startswith("club_")
    }
    followed_identifiers = {
        club_device_identifier(club_id) for club_id in followed_club_ids(entry)
    }
    return bool(club_identifiers) and not club_identifiers & followed_identifiers


def remove_unfollowed_club_devices(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Remove club devices that the entry no longer follows, with their entities."""
    device_registry = dr.async_get(hass)
    for device in dr.async_entries_for_config_entry(device_registry, entry.entry_id):
        if not is_unfollowed_club_device(entry, device):
            continue
        if device.config_entries == {entry.entry_id}:
            device_registry.async_remove_device(device.id)
        else:
            # Older Home Assistant versions let a device belong to several
            # entries; then only this entry lets go of it.
            device_registry.async_update_device(
                device.id, remove_config_entry_id=entry.entry_id
            )


class BasicFitClubCoordinator(DataUpdateCoordinator[dict[str, Club]]):
    """Fetches the followed clubs, keyed by club id."""

    def __init__(
        self,
        hass: HomeAssistant,
        client: BasicFitContentClient,
        club_ids: list[str],
    ) -> None:
        """Initialize the coordinator."""
        super().__init__(
            hass,
            _LOGGER,
            name=f"{DOMAIN}_clubs",
            update_interval=CLUB_SCAN_INTERVAL,
        )
        self.client = client
        self.club_ids = club_ids

    async def _async_update_data(self) -> dict[str, Club]:
        """Fetch every followed club. A club Basic-Fit no longer lists is left out."""
        clubs: dict[str, Club] = {}
        try:
            for club_id in self.club_ids:
                club = await self.client.get_club(club_id=club_id)
                if club is None:
                    _LOGGER.debug("Basic-Fit no longer lists club %s", club_id)
                    continue
                clubs[club_id] = club
        except BasicFitError as err:
            raise UpdateFailed(f"Error fetching Basic-Fit clubs: {err}") from err
        return clubs
