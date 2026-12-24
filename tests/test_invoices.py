"""Invoices: the sensors, the PDF download and failures of the member portal."""

from datetime import timedelta
from http import HTTPStatus
from unittest.mock import AsyncMock

import pytest
from basicfit.exceptions import (
    BasicFitAPIError,
    BasicFitAuthError,
    BasicFitNetworkError,
)
from freezegun.api import FrozenDateTimeFactory
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)
from pytest_homeassistant_custom_component.typing import ClientSessionGenerator

from custom_components.basic_fit.const import DOMAIN
from custom_components.basic_fit.diagnostics import async_get_config_entry_diagnostics
from custom_components.basic_fit.sensor import LatestInvoiceSensor

from .conftest import SetupIntegration

AMOUNT = "sensor.basic_fit_latest_invoice"
DATE = "sensor.basic_fit_latest_invoice_date"
PDF = b"%PDF-1.7 invoice"


def _pdf_path(entry: MockConfigEntry, invoice_id: str) -> str:
    return f"/api/basic_fit/invoices/{entry.entry_id}/{invoice_id}"


async def test_sensors_show_the_latest_invoice(
    hass: HomeAssistant, setup_integration: SetupIntegration
) -> None:
    """The amount carries the whole list; the date has its own sensor."""
    entry = await setup_integration([])

    amount = hass.states.get(AMOUNT)
    assert amount.state == "33.49"
    assert amount.attributes["unit_of_measurement"] == "EUR"
    assert amount.attributes["invoices"] == [
        {
            "date": "2026-12-14",
            "amount": 33.49,
            "description": "Drinks, Membership fee",
            "pdf_path": _pdf_path(entry, "10000000002"),
        },
        {
            "date": "2023-01-16",
            "amount": 29.99,
            "description": "Membership fee January",
            "pdf_path": _pdf_path(entry, "10000000001"),
        },
    ]
    assert hass.states.get(DATE).state == "2026-12-14"


async def test_invoice_list_stays_out_of_the_recorder() -> None:
    """The list repeats in every state and holds nothing worth a history."""
    assert "invoices" in LatestInvoiceSensor._unrecorded_attributes


async def test_sensors_belong_to_the_membership_device(
    hass: HomeAssistant,
    setup_integration: SetupIntegration,
    device_registry: dr.DeviceRegistry,
    entity_registry: er.EntityRegistry,
) -> None:
    """The invoice sensors add no device and keep the name of the existing one."""
    await setup_integration([])
    device_ids = {
        entity_registry.async_get(entity_id).device_id
        for entity_id in (AMOUNT, DATE, "sensor.basic_fit_home_club")
    }
    assert len(device_ids) == 1
    assert device_registry.async_get(device_ids.pop()).name == "Basic-Fit"


async def test_account_without_invoices(
    hass: HomeAssistant, setup_integration: SetupIntegration, account_client: AsyncMock
) -> None:
    """A new member has no invoice yet."""
    account_client.get_invoices.return_value = []
    await setup_integration([])
    assert hass.states.get(AMOUNT).state == "unknown"
    assert hass.states.get(AMOUNT).attributes["invoices"] == []
    assert hass.states.get(DATE).state == "unknown"


@pytest.mark.parametrize(
    "error",
    [
        BasicFitAPIError("member portal sign-in error", 403),
        BasicFitAuthError("the member portal refused the access token"),
    ],
)
async def test_portal_failure_at_setup_keeps_the_account_working(
    hass: HomeAssistant,
    setup_integration: SetupIntegration,
    account_client: AsyncMock,
    freezer: FrozenDateTimeFactory,
    error: Exception,
) -> None:
    """The account loads, nobody is asked to log in, and a retry follows."""
    account_client.get_invoices.side_effect = error
    entry = await setup_integration([])

    assert entry.state is ConfigEntryState.LOADED
    assert hass.config_entries.flow.async_progress() == []
    assert hass.states.get("sensor.basic_fit_home_club").state == "Test club"
    assert hass.states.get(AMOUNT).state == "unavailable"

    account_client.get_invoices.side_effect = None
    freezer.tick(timedelta(minutes=31))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert hass.states.get(AMOUNT).state == "33.49"


async def test_later_failure_keeps_the_known_invoices(
    hass: HomeAssistant,
    setup_integration: SetupIntegration,
    account_client: AsyncMock,
    freezer: FrozenDateTimeFactory,
) -> None:
    """An invoice does not change, so the list stays when an update fails."""
    entry = await setup_integration([])
    account_client.get_invoices.side_effect = BasicFitNetworkError("offline")
    calls_at_setup = account_client.get_invoices.await_count
    freezer.tick(timedelta(hours=12, minutes=1))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()

    assert account_client.get_invoices.await_count == calls_at_setup + 1
    assert hass.states.get(AMOUNT).state == "33.49"
    diagnostics = await async_get_config_entry_diagnostics(hass, entry)
    assert diagnostics["invoice_coordinator"] == {
        "last_update_success": False,
        "update_interval": "0:30:00",
        "invoices_count": 2,
    }


async def test_pdf_is_served_to_a_logged_in_user(
    hass: HomeAssistant,
    setup_integration: SetupIntegration,
    account_client: AsyncMock,
    hass_client: ClientSessionGenerator,
) -> None:
    """The PDF opens in the browser and has a file name with the date."""
    assert await async_setup_component(hass, "http", {})
    account_client.get_invoice_pdf.return_value = PDF
    entry = await setup_integration([])

    response = await (await hass_client()).get(_pdf_path(entry, "10000000002"))

    assert response.status == HTTPStatus.OK
    assert await response.read() == PDF
    assert response.content_type == "application/pdf"
    assert response.headers["Content-Disposition"] == (
        'inline; filename="Basic-Fit-2026-12-14-10000000002.pdf"'
    )
    account_client.get_invoice_pdf.assert_awaited_once_with("10000000002")


async def test_pdf_needs_a_login(
    hass: HomeAssistant,
    setup_integration: SetupIntegration,
    account_client: AsyncMock,
    hass_client_no_auth: ClientSessionGenerator,
) -> None:
    """Without a login or a signed link there is no invoice."""
    assert await async_setup_component(hass, "http", {})
    entry = await setup_integration([])

    response = await (await hass_client_no_auth()).get(_pdf_path(entry, "10000000002"))

    assert response.status == HTTPStatus.UNAUTHORIZED
    account_client.get_invoice_pdf.assert_not_awaited()


async def test_unknown_invoice_is_not_requested(
    hass: HomeAssistant,
    setup_integration: SetupIntegration,
    account_client: AsyncMock,
    hass_client: ClientSessionGenerator,
) -> None:
    """Only invoices in the account's list reach Basic-Fit."""
    assert await async_setup_component(hass, "http", {})
    entry = await setup_integration([])
    client = await hass_client()

    for path in (_pdf_path(entry, "999"), "/api/basic_fit/invoices/other/10000000002"):
        assert (await client.get(path)).status == HTTPStatus.NOT_FOUND

    assert await hass.config_entries.async_unload(entry.entry_id)
    assert entry.entry_id not in hass.data[DOMAIN]
    response = await client.get(_pdf_path(entry, "10000000002"))
    assert response.status == HTTPStatus.NOT_FOUND
    account_client.get_invoice_pdf.assert_not_awaited()


async def test_failed_pdf_download_is_reported(
    hass: HomeAssistant,
    setup_integration: SetupIntegration,
    account_client: AsyncMock,
    hass_client: ClientSessionGenerator,
) -> None:
    """The new tab shows a sentence instead of an empty page."""
    assert await async_setup_component(hass, "http", {})
    account_client.get_invoice_pdf.side_effect = BasicFitAPIError("PDF error", 500)
    entry = await setup_integration([])

    response = await (await hass_client()).get(_pdf_path(entry, "10000000002"))

    assert response.status == HTTPStatus.BAD_GATEWAY
    assert "Try again later" in await response.text()
