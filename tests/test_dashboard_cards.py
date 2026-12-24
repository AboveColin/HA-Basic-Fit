"""The integration serves its dashboard cards when a frontend is loaded."""

from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.core import HomeAssistant

from custom_components.basic_fit.dashboard_cards import (
    CARD_FILES,
    async_register_dashboard_cards,
    card_url,
)


@pytest.mark.parametrize("card_file", CARD_FILES, ids=lambda path: path.name)
async def test_card_file_ships_with_the_integration(card_file: Path) -> None:
    """The served path points at a file in the package."""
    assert card_file.is_file()
    assert "customElements.define" in card_file.read_text()


async def test_cards_are_not_registered_without_a_frontend(hass: HomeAssistant) -> None:
    """Tests and headless installs have no web server to serve the cards from."""
    with patch(
        "homeassistant.components.frontend.add_extra_js_url"
    ) as add_extra_js_url:
        await async_register_dashboard_cards(hass)
    add_extra_js_url.assert_not_called()


async def test_cards_are_served_and_loaded_with_a_frontend(hass: HomeAssistant) -> None:
    """With a frontend, the card files are served and added to every dashboard."""
    hass.http = MagicMock()
    hass.http.async_register_static_paths = AsyncMock()
    hass.config.components.add("frontend")
    with patch(
        "homeassistant.components.frontend.add_extra_js_url"
    ) as add_extra_js_url:
        await async_register_dashboard_cards(hass)

    (static_paths,) = hass.http.async_register_static_paths.await_args.args
    assert [(path.url_path, path.path) for path in static_paths] == [
        (card_url(card_file), str(card_file)) for card_file in CARD_FILES
    ]
    loaded_urls = [call.args[1] for call in add_extra_js_url.call_args_list]
    assert [url.partition("?v=")[0] for url in loaded_urls] == [
        card_url(card_file) for card_file in CARD_FILES
    ]
    versions = {url.partition("?v=")[2] for url in loaded_urls}
    assert [len(version) for version in versions] == [12] * len(CARD_FILES)
