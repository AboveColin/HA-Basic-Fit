"""Shared fixtures for the Basic-Fit tests."""

from collections.abc import Awaitable, Callable, Generator
from datetime import date
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
from basicfit import Invoice, InvoiceLine
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.basic_fit.const import CONF_REFRESH_TOKEN, DOMAIN

SetupIntegration = Callable[[list], Awaitable[MockConfigEntry]]

# Made-up invoices in the shape the library returns, most recent first.
INVOICES = [
    Invoice(
        invoice_id="10000000002",
        date=date(2026, 12, 14),
        amount=33.49,
        title="invoice",
        lines=[InvoiceLine("Drinks", 3.5), InvoiceLine("Membership fee", 29.99)],
    ),
    Invoice(
        invoice_id="10000000001",
        date=date(2023, 1, 16),
        amount=29.99,
        title="Membership fee January",
    ),
]


# Do not make enable_custom_integrations an autouse fixture. It depends on
# `hass`, so an autouse copy runs before a test's own `recorder_mock`, and the
# recorder then starts after `hass` instead of before it. A test that needs the
# recorder lists the fixtures in this order:
#     recorder_mock, enable_custom_integrations, hass
@pytest.fixture
def content_client() -> Generator[AsyncMock]:
    """Replace the public club-data client; by default no club matches."""
    client = AsyncMock()
    client.resolve_club.return_value = None
    client.get_club.return_value = None
    client.search_clubs.return_value = []
    with patch(
        "custom_components.basic_fit.clubs.BasicFitContentClient",
        return_value=client,
    ):
        yield client


@pytest.fixture
def account_client() -> AsyncMock:
    """Return the account client the integration talks to."""
    client = AsyncMock()
    client.get_member.return_value = SimpleNamespace(
        membership_type="Test", home_club="Test club", member_since=None
    )
    client.get_all_visits.return_value = []
    client.get_body_measurements.return_value = []
    client.get_badges.return_value = []
    client.get_streak.return_value = None
    client.get_invoices.return_value = INVOICES
    return client


@pytest.fixture
def setup_integration(
    hass: HomeAssistant,
    enable_custom_integrations: None,
    content_client: AsyncMock,
    account_client: AsyncMock,
) -> SetupIntegration:
    """Return a function that sets up the integration with given measurements."""

    async def _setup(measurements: list) -> MockConfigEntry:
        account_client.get_body_measurements.return_value = measurements

        config_entry = MockConfigEntry(
            domain=DOMAIN,
            unique_id="test-member",
            data={CONF_REFRESH_TOKEN: "test-refresh-token"},
        )
        config_entry.add_to_hass(hass)
        with patch(
            "custom_components.basic_fit.BasicFitClient.create",
            return_value=account_client,
        ):
            assert await hass.config_entries.async_setup(config_entry.entry_id)
            await hass.async_block_till_done()
        return config_entry

    return _setup
