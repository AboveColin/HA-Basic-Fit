"""Diagnostics support for the Basic-Fit integration."""

from __future__ import annotations

from typing import Any

from homeassistant.components.diagnostics import REDACTED, async_redact_data
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from .clubs import is_club_only_entry
from .const import DOMAIN

TO_REDACT = {
    "access_token",
    "refresh_token",
    "token",
    "access_expires_at",
    "obtained_at",
    "membership_number",
    "member_id",
    "card_number",
    "member_name",
    "authorization",
}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, config_entry: ConfigEntry
) -> dict[str, Any]:
    """Return diagnostics for a config entry (tokens and IDs redacted)."""
    data: dict[str, Any] = {
        "entry": {
            # An account entry's title is "Basic-Fit (<member name>)".
            "title": REDACTED,
            "data": async_redact_data(config_entry.data, TO_REDACT),
            "options": async_redact_data(config_entry.options, TO_REDACT),
        },
    }

    data["entry"]["club_only"] = is_club_only_entry(config_entry)

    if config_entry.entry_id not in hass.data.get(DOMAIN, {}):
        data["error"] = "Integration not initialized"
        return data

    domain_data = hass.data[DOMAIN][config_entry.entry_id]
    coordinator = domain_data.get("coordinator")

    if coordinator:
        info: dict[str, Any] = {
            "last_update_success": coordinator.last_update_success,
            "update_interval": str(coordinator.update_interval),
        }
        if coordinator.data:
            member = coordinator.data.get("member")
            stats = coordinator.data.get("stats") or {}
            info["data_summary"] = {
                "membership_type": getattr(member, "membership_type", None),
                "home_club": getattr(member, "home_club", None),
                "visits_total": stats.get("visits_total"),
                "visits_this_month": stats.get("visits_this_month"),
                "visits_this_year": stats.get("visits_this_year"),
                "measurements_count": len(coordinator.data.get("measurements") or []),
                "badges_count": len(coordinator.data.get("badges") or []),
            }
        data["coordinator"] = info

    invoice_coordinator = domain_data.get("invoice_coordinator")
    if invoice_coordinator:
        data["invoice_coordinator"] = {
            "last_update_success": invoice_coordinator.last_update_success,
            "update_interval": str(invoice_coordinator.update_interval),
            "invoices_count": len(invoice_coordinator.data or []),
        }

    club_coordinator = domain_data.get("club_coordinator")
    if club_coordinator:
        loaded_clubs = club_coordinator.data or {}
        data["club_coordinator"] = {
            "last_update_success": club_coordinator.last_update_success,
            "update_interval": str(club_coordinator.update_interval),
            "followed_club_ids": club_coordinator.club_ids,
            "clubs": {
                club_id: {
                    "name": club.name,
                    "closed": club.closed,
                    "closure_type": club.closure_type,
                    "has_busyness_profile": club.busyness_profile is not None,
                    "has_opening_hours": bool(club.hours),
                }
                for club_id, club in loaded_clubs.items()
            },
        }

    return data
