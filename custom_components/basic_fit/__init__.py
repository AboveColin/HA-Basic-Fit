"""The Basic-Fit integration."""

from __future__ import annotations

import logging
from datetime import timedelta

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed, ConfigEntryNotReady
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.typing import ConfigType
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

_LOGGER = logging.getLogger(__name__)

try:
    from basicfit import BasicFitClient, TokenSet
    from basicfit.exceptions import BasicFitAuthError, BasicFitError
except ImportError as err:  # pragma: no cover - handled by manifest requirements
    _LOGGER.error("Failed to import the basicfit package: %s", err)
    raise

from .clubs import (
    BasicFitClubCoordinator,
    async_resolve_home_club,
    content_client,
    followed_club_ids,
    is_club_only_entry,
    is_unfollowed_club_device,
    remove_unfollowed_club_devices,
)
from .const import (
    CONF_ACCESS_EXPIRES_AT,
    CONF_ACCESS_TOKEN,
    CONF_CLIENT_ID,
    CONF_CLUBS,
    CONF_OBTAINED_AT,
    CONF_REDIRECT_URI,
    CONF_REFRESH_TOKEN,
    DOMAIN,
)
from .dashboard_cards import async_register_dashboard_cards
from .invoices import BasicFitInvoiceCoordinator, BasicFitInvoicePdfView

ACCOUNT_PLATFORMS = [
    Platform.SENSOR,
    Platform.BINARY_SENSOR,
    Platform.CALENDAR,
]
CLUB_ONLY_PLATFORMS = [
    Platform.SENSOR,
    Platform.BINARY_SENSOR,
]

SCAN_INTERVAL = timedelta(minutes=30)

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Serve the dashboard cards and the invoice PDFs."""
    await async_register_dashboard_cards(hass)
    if hass.http is not None:
        hass.http.register_view(BasicFitInvoicePdfView)
    return True


def tokens_from_entry(entry: ConfigEntry) -> TokenSet:
    """Rebuild a :class:`TokenSet` from stored config-entry data."""
    data = entry.data
    return TokenSet(
        refresh_token=data[CONF_REFRESH_TOKEN],
        access_token=data.get(CONF_ACCESS_TOKEN),
        access_expires_at=data.get(CONF_ACCESS_EXPIRES_AT),
        client_id=data.get(CONF_CLIENT_ID),
        redirect_uri=data.get(CONF_REDIRECT_URI),
        obtained_at=data.get(CONF_OBTAINED_AT),
    )


class BasicFitDataUpdateCoordinator(DataUpdateCoordinator):
    """Coordinator that polls the Basic-Fit account for a single membership."""

    def __init__(self, hass: HomeAssistant, client: BasicFitClient) -> None:
        """Initialize the coordinator."""
        super().__init__(
            hass,
            _LOGGER,
            name=DOMAIN,
            update_interval=SCAN_INTERVAL,
        )
        self.client = client

    async def _async_update_data(self) -> dict:
        """Fetch membership, visits, measurements and badges."""
        try:
            member = await self.client.get_member()
            visits = await self.client.get_all_visits()
            try:
                measurements = await self.client.get_body_measurements()
            except BasicFitAuthError:
                raise
            except BasicFitError as err:
                _LOGGER.debug("Body measurements unavailable: %s", err)
                measurements = []
            try:
                badges = await self.client.get_badges()
            except BasicFitAuthError:
                raise
            except BasicFitError as err:
                _LOGGER.debug("Badges unavailable: %s", err)
                # None (not []) marks "unknown", so the badge sensor doesn't
                # report a real zero into long-term statistics.
                badges = None
            try:
                streak = await self.client.get_streak()
            except BasicFitAuthError:
                raise
            except BasicFitError as err:
                _LOGGER.debug("Streak unavailable: %s", err)
                streak = None
        except BasicFitAuthError as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except BasicFitError as err:
            raise UpdateFailed(f"Error communicating with Basic-Fit: {err}") from err

        return {
            "member": member,
            "visits": visits,
            "measurements": measurements,
            "badges": badges,
            "streak": streak,
            "stats": _visit_stats(visits),
        }


def _visit_stats(visits: list) -> dict:
    """Derive convenience counters from the gym-visit list."""
    # dt_util.now() honours Home Assistant's configured timezone; date.today()
    # would use the host's, so "this month" would roll over at the wrong hour.
    today = dt_util.now().date()
    month_prefix = today.strftime("%Y-%m")
    year_prefix = today.strftime("%Y")
    this_month = sum(1 for v in visits if str(v.date or "").startswith(month_prefix))
    this_year = sum(1 for v in visits if str(v.date or "").startswith(year_prefix))
    dates = sorted(str(v.date) for v in visits if v.date)
    return {
        "visits_total": len(visits),
        "visits_this_month": this_month,
        "visits_this_year": this_year,
        "last_visit": visits[0] if visits else None,
        "earliest_visit": dates[0] if dates else None,
    }


def platforms_for(entry: ConfigEntry) -> list[Platform]:
    """Return the platforms an entry sets up; a club-only entry has no calendar."""
    return CLUB_ONLY_PLATFORMS if is_club_only_entry(entry) else ACCOUNT_PLATFORMS


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up Basic-Fit from a config entry."""
    entry_data: dict = {}
    if not is_club_only_entry(entry):
        entry_data = await _async_setup_account(hass, entry)
        if CONF_CLUBS not in entry.options:
            await _async_follow_home_club(hass, entry, entry_data["coordinator"])

    club_coordinator = BasicFitClubCoordinator(
        hass, content_client(hass), followed_club_ids(entry)
    )
    if is_club_only_entry(entry):
        await club_coordinator.async_config_entry_first_refresh()
    else:
        # A failing club lookup must not keep the account sensors from loading.
        await club_coordinator.async_refresh()
    entry_data["club_coordinator"] = club_coordinator

    remove_unfollowed_club_devices(hass, entry)

    hass.data.setdefault(DOMAIN, {})
    hass.data[DOMAIN][entry.entry_id] = entry_data

    entry.async_on_unload(entry.add_update_listener(_async_apply_club_change))
    await hass.config_entries.async_forward_entry_setups(entry, platforms_for(entry))
    return True


async def _async_setup_account(hass: HomeAssistant, entry: ConfigEntry) -> dict:
    """Create the account client and load the membership data."""
    session = async_get_clientsession(hass)

    def save_tokens(tokens: TokenSet) -> None:
        """Persist the rotated token set back onto the config entry."""
        hass.config_entries.async_update_entry(
            entry,
            data={
                **entry.data,
                CONF_REFRESH_TOKEN: tokens.refresh_token,
                CONF_ACCESS_TOKEN: tokens.access_token,
                CONF_ACCESS_EXPIRES_AT: tokens.access_expires_at,
                CONF_CLIENT_ID: tokens.client_id,
                CONF_REDIRECT_URI: tokens.redirect_uri,
                CONF_OBTAINED_AT: tokens.obtained_at,
            },
        )

    client = BasicFitClient.create(
        tokens_from_entry(entry),
        session=session,
        token_updated=save_tokens,
    )

    coordinator = BasicFitDataUpdateCoordinator(hass, client)
    try:
        await coordinator.async_config_entry_first_refresh()
    except ConfigEntryAuthFailed:
        raise
    except UpdateFailed as err:
        raise ConfigEntryNotReady(str(err)) from err

    invoice_coordinator = BasicFitInvoiceCoordinator(hass, client)
    # A failing invoice list must not keep the account sensors from loading.
    await invoice_coordinator.async_refresh()

    return {
        "client": client,
        "coordinator": coordinator,
        "invoice_coordinator": invoice_coordinator,
    }


async def _async_follow_home_club(
    hass: HomeAssistant,
    entry: ConfigEntry,
    coordinator: BasicFitDataUpdateCoordinator,
) -> None:
    """Follow the member's home club when the user has not chosen clubs yet.

    The clubs option is only written when the home club resolves, so a later
    setup tries again; an empty list written by the user is left alone.
    """
    member = (coordinator.data or {}).get("member")
    if member is None:
        return
    try:
        home_club = await async_resolve_home_club(hass, member)
    except BasicFitError as err:
        _LOGGER.debug("Could not look up the Basic-Fit home club: %s", err)
        return
    if home_club is None:
        _LOGGER.debug("The member's home club does not match a Basic-Fit club")
        return
    hass.config_entries.async_update_entry(
        entry, options={**entry.options, CONF_CLUBS: [home_club.club_id]}
    )


async def _async_apply_club_change(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Follow the clubs in the entry's options without reloading the entry.

    A reload would make every entity of the entry unavailable for a moment.
    Instead the devices of dropped clubs are removed, and the platforms add
    entities for new clubs when the coordinator has fetched them. Token
    rotation also updates the entry; it leaves the clubs unchanged.
    """
    club_coordinator: BasicFitClubCoordinator = hass.data[DOMAIN][entry.entry_id][
        "club_coordinator"
    ]
    club_ids = followed_club_ids(entry)
    if club_coordinator.club_ids == club_ids:
        return
    club_coordinator.club_ids = club_ids
    remove_unfollowed_club_devices(hass, entry)
    await club_coordinator.async_refresh()


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a config entry."""
    if unload_ok := await hass.config_entries.async_unload_platforms(
        entry, platforms_for(entry)
    ):
        hass.data[DOMAIN].pop(entry.entry_id, None)
    return unload_ok


async def async_remove_config_entry_device(
    hass: HomeAssistant, entry: ConfigEntry, device: dr.DeviceEntry
) -> bool:
    """Allow deleting a club device the entry no longer follows."""
    return is_unfollowed_club_device(entry, device)
