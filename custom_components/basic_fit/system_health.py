"""System health for the Basic-Fit integration."""

from __future__ import annotations

from typing import Any

from homeassistant.core import HomeAssistant, callback

from .const import DOMAIN


@callback
def async_register(
    hass: HomeAssistant,
    register: Any,  # type: ignore[type-arg]
) -> None:
    """Register system health callbacks."""
    register.async_register_info(async_check_api_health)


def _entry_is_healthy(hass: HomeAssistant, entry_id: str) -> bool:
    """Return True when every coordinator of a loaded entry last updated fine."""
    domain_data = hass.data.get(DOMAIN, {}).get(entry_id)
    if not domain_data:
        return False
    coordinators = [
        domain_data[key]
        for key in ("coordinator", "club_coordinator")
        if domain_data.get(key) is not None
    ]
    return bool(coordinators) and all(
        coordinator.last_update_success for coordinator in coordinators
    )


async def async_check_api_health(hass: HomeAssistant) -> dict[str, Any]:
    """Report whether the Basic-Fit entries are being polled successfully."""
    data: dict[str, Any] = {}

    entries = hass.config_entries.async_entries(DOMAIN)
    if not entries:
        data["status"] = "not_configured"
        return data

    total = len(entries)
    healthy = sum(1 for entry in entries if _entry_is_healthy(hass, entry.entry_id))

    data["status"] = "ok" if healthy == total else "error"
    data["configured_entries"] = total
    data["healthy_entries"] = healthy
    if healthy < total:
        data["error"] = f"{total - healthy} of {total} entries are not responding"
    return data
