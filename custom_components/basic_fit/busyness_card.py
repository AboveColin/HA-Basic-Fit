"""Serve the club busyness dashboard card from the integration."""

from __future__ import annotations

import hashlib
import logging
from pathlib import Path

from homeassistant.core import HomeAssistant

from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)

CARD_FILE = Path(__file__).parent / "frontend" / "basic-fit-busyness-card.js"
CARD_URL = f"/{DOMAIN}/basic-fit-busyness-card.js"


def _card_version() -> str:
    """Return a short hash of the card file, so a changed card skips the cache."""
    return hashlib.sha256(CARD_FILE.read_bytes()).hexdigest()[:12]


async def async_register_busyness_card(hass: HomeAssistant) -> None:
    """Serve the card file and load it in every dashboard.

    Without a web server or frontend, as in tests or a headless install,
    there is nothing to register.
    """
    if hass.http is None or "frontend" not in hass.config.components:
        _LOGGER.debug("No frontend loaded; the busyness card is not registered")
        return

    # Imported here: both components are after_dependencies, not dependencies.
    from homeassistant.components.frontend import add_extra_js_url
    from homeassistant.components.http import StaticPathConfig

    await hass.http.async_register_static_paths(
        [StaticPathConfig(CARD_URL, str(CARD_FILE), cache_headers=True)]
    )
    version = await hass.async_add_executor_job(_card_version)
    add_extra_js_url(hass, f"{CARD_URL}?v={version}")
