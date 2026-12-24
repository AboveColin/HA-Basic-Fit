"""Invoices: fetching the list and serving the PDFs."""

from __future__ import annotations

import logging
from datetime import timedelta
from http import HTTPStatus

from aiohttp import web
from basicfit import BasicFitClient, Invoice
from basicfit.exceptions import BasicFitError
from homeassistant.components.http import KEY_HASS, HomeAssistantView
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)

# Basic-Fit bills every four weeks.
INVOICE_SCAN_INTERVAL = timedelta(hours=12)
INVOICE_RETRY_INTERVAL = timedelta(minutes=30)

INVOICE_PDF_URL = f"/api/{DOMAIN}/invoices/{{entry_id}}/{{invoice_id}}"


def invoice_pdf_path(entry_id: str, invoice: Invoice) -> str:
    """Return the URL path that serves the PDF of an invoice."""
    return INVOICE_PDF_URL.format(entry_id=entry_id, invoice_id=invoice.invoice_id)


class BasicFitInvoiceCoordinator(DataUpdateCoordinator[list[Invoice]]):
    """Fetches the invoices of an account, most recent first."""

    def __init__(self, hass: HomeAssistant, client: BasicFitClient) -> None:
        """Initialize the coordinator."""
        super().__init__(
            hass,
            _LOGGER,
            name=f"{DOMAIN}_invoices",
            update_interval=INVOICE_SCAN_INTERVAL,
        )
        self.client = client

    async def _async_update_data(self) -> list[Invoice]:
        """Fetch the invoices, and try again sooner after a failure.

        A refused sign-in is an ordinary failure here. The member portal has
        its own sign-in, and the account coordinator already asks the user to
        log in again when the token itself is no longer valid.
        """
        try:
            invoices = await self.client.get_invoices()
        except BasicFitError as err:
            self.update_interval = INVOICE_RETRY_INTERVAL
            raise UpdateFailed(f"Error fetching Basic-Fit invoices: {err}") from err
        self.update_interval = INVOICE_SCAN_INTERVAL
        return invoices


class BasicFitInvoicePdfView(HomeAssistantView):
    """Serves an invoice PDF, fetched from Basic-Fit on request."""

    url = INVOICE_PDF_URL
    name = f"api:{DOMAIN}:invoice"

    async def get(
        self, request: web.Request, entry_id: str, invoice_id: str
    ) -> web.Response:
        """Return the PDF of an invoice in the account's list."""
        entry_data = request.app[KEY_HASS].data.get(DOMAIN, {}).get(entry_id, {})
        coordinator: BasicFitInvoiceCoordinator | None = entry_data.get(
            "invoice_coordinator"
        )
        invoices = (coordinator.data if coordinator else None) or []
        invoice = next((i for i in invoices if i.invoice_id == invoice_id), None)
        if coordinator is None or invoice is None:
            return web.Response(
                status=HTTPStatus.NOT_FOUND, text="Basic-Fit invoice not found"
            )

        try:
            pdf = await coordinator.client.get_invoice_pdf(invoice_id)
        except BasicFitError as err:
            _LOGGER.warning("Could not fetch a Basic-Fit invoice PDF: %s", err)
            return web.Response(
                status=HTTPStatus.BAD_GATEWAY,
                text="Basic-Fit did not return this invoice. Try again later.",
            )

        filename = f"Basic-Fit-{invoice.date.isoformat()}-{invoice_id}.pdf"
        return web.Response(
            body=pdf,
            content_type="application/pdf",
            headers={
                "Content-Disposition": f'inline; filename="{filename}"',
                "Cache-Control": "private, no-store",
                "X-Content-Type-Options": "nosniff",
            },
        )
