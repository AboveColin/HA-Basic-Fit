"""Serve the dashboard cards from the integration."""

from __future__ import annotations

import hashlib
import logging
from pathlib import Path

from homeassistant.core import HomeAssistant

from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)

FRONTEND_DIRECTORY = Path(__file__).parent / "frontend"
CARD_FILES = (
    FRONTEND_DIRECTORY / "basic-fit-busyness-card.js",
    FRONTEND_DIRECTORY / "basic-fit-invoices-card.js",
)


def card_url(card_file: Path) -> str:
    """Return the URL path a card file is served on."""
    return f"/{DOMAIN}/{card_file.name}"


def _card_version(card_file: Path) -> str:
    """Return a short hash of the card file, so a changed card skips the cache."""
    return hashlib.sha256(card_file.read_bytes()).hexdigest()[:12]


async def async_register_dashboard_cards(hass: HomeAssistant) -> None:
    """Serve the card files and load them in every dashboard.

    Without a web server or frontend, as in tests or a headless install,
    there is nothing to register.
    """
    if hass.http is None or "frontend" not in hass.config.components:
        _LOGGER.debug("No frontend loaded; the dashboard cards are not registered")
        return

    # Imported here: both components are after_dependencies, not dependencies.
    from homeassistant.components.frontend import add_extra_js_url
    from homeassistant.components.http import StaticPathConfig

    await hass.http.async_register_static_paths(
        [
            StaticPathConfig(card_url(card_file), str(card_file), cache_headers=True)
            for card_file in CARD_FILES
        ]
    )
    for card_file in CARD_FILES:
        version = await hass.async_add_executor_job(_card_version, card_file)
        add_extra_js_url(hass, f"{card_url(card_file)}?v={version}")
