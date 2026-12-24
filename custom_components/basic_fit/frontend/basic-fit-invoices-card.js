// Basic-Fit invoices card.
//
// Lists the invoices of one year with buttons to view or download the PDF. It
// reads the `invoices` attribute of the Basic-Fit "Latest invoice" sensor. The
// PDF links are signed by Home Assistant when a button is pressed. The
// integration serves this file and loads it in every dashboard; no separate
// install is needed.

const CARD_TYPE = "basic-fit-invoices-card";

const TEXT = {
  en: {
    title: "Basic-Fit invoices",
    invoice: "invoice",
    invoices: "invoices",
    view: "View invoice",
    download: "Download invoice",
    noEntity: "Choose the Basic-Fit \"Latest invoice\" sensor.",
    unavailable: "Basic-Fit did not return the invoices. The integration tries again every 30 minutes.",
    noInvoices: "There are no invoices.",
    linkFailed: "Home Assistant could not create a link to this invoice.",
  },
  nl: {
    title: "Basic-Fit-facturen",
    invoice: "factuur",
    invoices: "facturen",
    view: "Factuur bekijken",
    download: "Factuur downloaden",
    noEntity: "Kies de Basic-Fit-sensor \"Laatste factuur\".",
    unavailable: "Basic-Fit gaf de facturen niet terug. De integratie probeert het elke 30 minuten opnieuw.",
    noInvoices: "Er zijn geen facturen.",
    linkFailed: "Home Assistant kon geen link naar deze factuur maken.",
  },
};

function escapeHtml(text) {
  return String(text)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function invoiceYear(invoice) {
  return invoice.date.slice(0, 4);
}

class BasicFitInvoicesCard extends HTMLElement {
  static getConfigForm() {
    return {
      schema: [
        {
          name: "entity",
          required: true,
          selector: {
            entity: {
              filter: { integration: "basic_fit", domain: "sensor", device_class: "monetary" },
            },
          },
        },
        { name: "title", selector: { text: {} } },
      ],
    };
  }

  static getStubConfig(hass) {
    const entity = Object.keys(hass.states).find(
      (entityId) =>
        entityId.startsWith("sensor.") &&
        hass.entities?.[entityId]?.platform === "basic_fit" &&
        hass.states[entityId].attributes.device_class === "monetary",
    );
    return { entity: entity || "" };
  }

  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._chosenYear = null; // null follows the most recent invoice
  }

  setConfig(config) {
    if (!config || typeof config.entity !== "string") {
      throw new Error("Set `entity` to the Basic-Fit latest invoice sensor");
    }
    this._config = config;
    this._render();
  }

  set hass(hass) {
    const stateObj = hass.states[this._config?.entity];
    const language = hass.locale?.language || hass.language || "en";
    const changed =
      !this._hass || stateObj !== this._stateObj || language !== this._language;
    this._hass = hass;
    this._stateObj = stateObj;
    this._language = language;
    if (changed) this._render();
  }

  getCardSize() {
    return 6;
  }

  getGridOptions() {
    return { columns: 12, min_columns: 6 };
  }

  _text() {
    const base = (this._language || "en").split("-")[0];
    return TEXT[base] || TEXT.en;
  }

  _render() {
    if (!this._config || !this._hass) return;
    const text = this._text();
    if (!this._stateObj) {
      this._renderMessage(text.noEntity);
      return;
    }
    if (this._stateObj.state === "unavailable") {
      this._renderMessage(text.unavailable);
      return;
    }
    const invoices = this._stateObj.attributes.invoices;
    if (!invoices) {
      this._renderMessage(text.noEntity);
      return;
    }
    if (!invoices.length) {
      this._renderMessage(text.noInvoices);
      return;
    }

    const years = [...new Set(invoices.map(invoiceYear))];
    const year = years.includes(this._chosenYear) ? this._chosenYear : years[0];
    const invoicesOfYear = invoices.filter((invoice) => invoiceYear(invoice) === year);

    const money = new Intl.NumberFormat(this._language, {
      style: "currency",
      currency: this._stateObj.attributes.unit_of_measurement,
    });
    const day = new Intl.DateTimeFormat(this._language, {
      day: "numeric",
      month: "long",
      timeZone: "UTC",
    });
    const total = invoicesOfYear.reduce((sum, invoice) => sum + invoice.amount, 0);
    const noun = invoicesOfYear.length === 1 ? text.invoice : text.invoices;

    const yearButtons = years
      .map(
        (name) => `
        <button class="year${name === year ? " chosen" : ""}" data-year="${escapeHtml(name)}"
          aria-pressed="${name === year}">${escapeHtml(name)}</button>`,
      )
      .join("");

    const rows = invoicesOfYear
      .map((invoice, index) => {
        const date = day.format(new Date(`${invoice.date}T00:00:00Z`));
        const button = (action, icon) => `
          <button class="action" data-action="${action}" data-index="${index}"
            title="${escapeHtml(text[action])}"
            aria-label="${escapeHtml(`${text[action]}, ${date} ${year}`)}">
            <ha-icon icon="${icon}"></ha-icon>
          </button>`;
        return `
        <li>
          <div class="details">
            <div class="date">${escapeHtml(date)}</div>
            <div class="description" title="${escapeHtml(invoice.description)}">${escapeHtml(invoice.description)}</div>
          </div>
          <div class="amount">${escapeHtml(money.format(invoice.amount))}</div>
          ${button("view", "mdi:eye-outline")}
          ${button("download", "mdi:download")}
        </li>`;
      })
      .join("");

    this.shadowRoot.innerHTML = `
      ${STYLE}
      <ha-card>
        <div class="header">
          <div class="title">${escapeHtml(this._config.title || text.title)}</div>
          <div class="years" role="group">${yearButtons}</div>
        </div>
        <div class="summary">${invoicesOfYear.length} ${escapeHtml(noun)} · ${escapeHtml(money.format(total))}</div>
        <ul>${rows}</ul>
        <div class="error" role="alert"></div>
      </ha-card>`;

    this.shadowRoot.querySelectorAll(".year").forEach((button) =>
      button.addEventListener("click", () => {
        this._chosenYear = button.dataset.year;
        this._render();
      }),
    );
    this.shadowRoot.querySelectorAll(".action").forEach((button) =>
      button.addEventListener("click", () =>
        this._openPdf(
          invoicesOfYear[Number(button.dataset.index)],
          button.dataset.action === "download",
        ),
      ),
    );
  }

  // A plain link cannot carry the login, so Home Assistant signs the path. The
  // signed link is short-lived, which is why it is made on the press.
  async _openPdf(invoice, asDownload) {
    const error = this.shadowRoot.querySelector(".error");
    error.textContent = "";
    let signed;
    try {
      signed = await this._hass.callWS({ type: "auth/sign_path", path: invoice.pdf_path });
    } catch (err) {
      console.error("Could not sign the invoice link", err);
      error.textContent = this._text().linkFailed;
      return;
    }
    const link = document.createElement("a");
    link.href = this._hass.hassUrl ? this._hass.hassUrl(signed.path) : signed.path;
    link.target = "_blank";
    link.rel = "noreferrer";
    if (asDownload) link.download = "";
    document.body.appendChild(link);
    link.click();
    link.remove();
  }

  _renderMessage(message) {
    this.shadowRoot.innerHTML = `
      ${STYLE}
      <ha-card><div class="empty">${escapeHtml(message)}</div></ha-card>`;
  }
}

const STYLE = `
<style>
  ha-card { padding: 16px; }
  .header {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 8px 16px;
  }
  .title {
    font-size: var(--ha-font-size-l, 16px);
    font-weight: var(--ha-font-weight-medium, 500);
    color: var(--primary-text-color);
  }
  .years { display: flex; flex-wrap: wrap; gap: 2px; }
  .year {
    border: none;
    border-radius: 999px;
    padding: 4px 8px;
    background: none;
    color: var(--secondary-text-color);
    font: inherit;
    font-size: var(--ha-font-size-s, 12px);
    cursor: pointer;
  }
  .year.chosen {
    background: var(--primary-color);
    color: var(--text-primary-color, #fff);
  }
  .summary {
    margin: 12px 0 4px;
    color: var(--secondary-text-color);
    font-size: var(--ha-font-size-m, 14px);
  }
  ul { list-style: none; margin: 0; padding: 0; }
  li {
    display: flex;
    align-items: center;
    gap: 4px;
    padding: 6px 0;
    border-top: 1px solid var(--divider-color);
  }
  .details { flex: 1; min-width: 0; }
  .date { color: var(--primary-text-color); font-size: var(--ha-font-size-m, 14px); }
  .description {
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
    color: var(--secondary-text-color);
    font-size: var(--ha-font-size-s, 12px);
  }
  .amount {
    margin: 0 4px 0 8px;
    color: var(--primary-text-color);
    font-size: var(--ha-font-size-m, 14px);
    font-variant-numeric: tabular-nums;
    white-space: nowrap;
  }
  .action {
    display: flex;
    border: none;
    border-radius: 50%;
    padding: 8px;
    background: none;
    color: var(--secondary-text-color);
    cursor: pointer;
  }
  .action:hover { color: var(--primary-color); }
  .error { color: var(--error-color); font-size: var(--ha-font-size-s, 12px); }
  .empty {
    padding: 24px 0;
    color: var(--secondary-text-color);
    font-size: var(--ha-font-size-s, 12px);
    text-align: center;
  }
</style>`;

// The integration loads this module early, before the dashboard code. A card
// defined that early was not found by the dashboard on Home Assistant
// 2026.9.3 ("Custom element doesn't exist"), so wait for the dashboard first.
await customElements.whenDefined("ha-panel-lovelace");

if (!customElements.get(CARD_TYPE)) {
  customElements.define(CARD_TYPE, BasicFitInvoicesCard);
  window.customCards = window.customCards || [];
  window.customCards.push({
    type: CARD_TYPE,
    name: "Basic-Fit invoices",
    description: "Your Basic-Fit invoices per year, to view or download as PDF.",
    preview: false,
    documentationURL: "https://github.com/abovecolin/HA-Basic-Fit#invoices",
  });
}
