"""The integration serves the club busyness card when a frontend is loaded."""

from unittest.mock import AsyncMock, MagicMock, patch

from homeassistant.core import HomeAssistant

from custom_components.basic_fit.busyness_card import (
    CARD_FILE,
    CARD_URL,
    async_register_busyness_card,
)


async def test_card_file_ships_with_the_integration() -> None:
    """The served path points at a file in the package."""
    assert CARD_FILE.is_file()
    assert "customElements.define" in CARD_FILE.read_text()


async def test_card_is_not_registered_without_a_frontend(hass: HomeAssistant) -> None:
    """Tests and headless installs have no web server to serve the card from."""
    with patch(
        "homeassistant.components.frontend.add_extra_js_url"
    ) as add_extra_js_url:
        await async_register_busyness_card(hass)
    add_extra_js_url.assert_not_called()


async def test_card_is_served_and_loaded_with_a_frontend(hass: HomeAssistant) -> None:
    """With a frontend, the card file is served and added to every dashboard."""
    hass.http = MagicMock()
    hass.http.async_register_static_paths = AsyncMock()
    hass.config.components.add("frontend")
    with patch(
        "homeassistant.components.frontend.add_extra_js_url"
    ) as add_extra_js_url:
        await async_register_busyness_card(hass)

    (static_paths,) = hass.http.async_register_static_paths.await_args.args
    assert static_paths[0].url_path == CARD_URL
    assert static_paths[0].path == str(CARD_FILE)
    url = add_extra_js_url.call_args.args[1]
    assert url.startswith(f"{CARD_URL}?v=")
    assert len(url.removeprefix(f"{CARD_URL}?v=")) == 12
