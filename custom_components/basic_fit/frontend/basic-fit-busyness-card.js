// Basic-Fit club busyness card.
//
// Shows a club's typical busyness for every hour of a day as bars, like
// "popular times" on a map. It reads the `week`, `weekly_peak` and
// `closed_hours` attributes of a Basic-Fit "Expected busyness" sensor, so it
// makes no request of its own. The integration serves this file and loads it
// in every dashboard; no separate install is needed.

const CARD_TYPE = "basic-fit-busyness-card";
const WEEKDAY_NAMES = [
  "monday",
  "tuesday",
  "wednesday",
  "thursday",
  "friday",
  "saturday",
  "sunday",
];
const HOURS = Array.from({ length: 24 }, (_, hour) => hour);

const TEXT = {
  en: {
    now: "Now",
    busiest: "Busiest",
    closed: "Closed",
    quiet: "Usually quiet",
    notTooBusy: "Usually not too busy",
    busy: "Usually busy",
    veryBusy: "Usually very busy",
    footnote: "Typical week, not a live count",
    noEntity: "Choose a Basic-Fit \"Expected busyness\" sensor.",
    noData: "This sensor has no busyness data.",
    noDataDay: "No busyness data for this day.",
  },
  nl: {
    now: "Nu",
    busiest: "Drukst",
    closed: "Gesloten",
    quiet: "Meestal rustig",
    notTooBusy: "Meestal niet te druk",
    busy: "Meestal druk",
    veryBusy: "Meestal erg druk",
    footnote: "Een gemiddelde week, geen live telling",
    noEntity: "Kies een Basic-Fit-sensor \"Expected busyness\".",
    noData: "Deze sensor heeft geen drukte-gegevens.",
    noDataDay: "Geen drukte-gegevens voor deze dag.",
  },
};

function hourLabel(hour) {
  return `${String(hour).padStart(2, "0")}:00`;
}

function escapeHtml(text) {
  return String(text)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function busynessLevel(percent, text) {
  if (percent < 25) return text.quiet;
  if (percent < 50) return text.notTooBusy;
  if (percent < 75) return text.busy;
  return text.veryBusy;
}

// The profile hours are the club's local time, which the integration reads as
// Home Assistant's time zone, so "now" is taken in that zone too.
function clubNow(timeZone) {
  const parts = new Intl.DateTimeFormat("en-US", {
    timeZone,
    weekday: "long",
    hour: "2-digit",
    hourCycle: "h23",
  }).formatToParts(new Date());
  const part = (type) => parts.find((item) => item.type === type).value;
  return { day: part("weekday").toLowerCase(), hour: Number(part("hour")) };
}

function shortWeekdayNames(language) {
  const format = new Intl.DateTimeFormat(language, {
    weekday: "short",
    timeZone: "UTC",
  });
  // 2024-01-01 was a Monday.
  return WEEKDAY_NAMES.map((_, index) =>
    format.format(new Date(Date.UTC(2024, 0, 1 + index))),
  );
}

class BasicFitBusynessCard extends HTMLElement {
  static getConfigForm() {
    return {
      schema: [
        {
          name: "entity",
          required: true,
          selector: { entity: { filter: { integration: "basic_fit", domain: "sensor" } } },
        },
        { name: "title", selector: { text: {} } },
      ],
    };
  }

  static getStubConfig(hass) {
    const entity = Object.keys(hass.states).find(
      (entityId) =>
        entityId.startsWith("sensor.") &&
        hass.states[entityId].attributes.week !== undefined &&
        hass.states[entityId].attributes.weekly_peak !== undefined,
    );
    return { entity: entity || "" };
  }

  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._chosenDay = null; // null follows today
    this._pinnedHour = null; // set by a tap on a bar
  }

  setConfig(config) {
    if (!config || typeof config.entity !== "string") {
      throw new Error("Set `entity` to a Basic-Fit expected busyness sensor");
    }
    this._config = config;
    this._render();
  }

  set hass(hass) {
    const stateObj = hass.states[this._config?.entity];
    const language = hass.locale?.language || hass.language || "en";
    const changed =
      !this._hass ||
      stateObj !== this._stateObj ||
      language !== this._language;
    this._hass = hass;
    this._stateObj = stateObj;
    this._language = language;
    if (changed) this._render();
  }

  getCardSize() {
    return 4;
  }

  getGridOptions() {
    return { columns: 12, min_columns: 6 };
  }

  _text() {
    const base = (this._language || "en").split("-")[0];
    return TEXT[base] || TEXT.en;
  }

  _title() {
    if (this._config.title) return this._config.title;
    const entityEntry = this._hass.entities?.[this._config.entity];
    const device = entityEntry?.device_id && this._hass.devices?.[entityEntry.device_id];
    return device?.name_by_user || device?.name || this._stateObj.attributes.friendly_name;
  }

  _render() {
    if (!this._config || !this._hass) return;
    const text = this._text();
    const attributes = this._stateObj?.attributes;
    if (!attributes) {
      this._renderMessage(text.noEntity);
      return;
    }
    if (!attributes.week || !attributes.weekly_peak) {
      this._renderMessage(text.noData);
      return;
    }

    const now = clubNow(this._hass.config.time_zone);
    const day = this._chosenDay || now.day;
    const isToday = day === now.day;
    const values = attributes.week[day] || {};
    const closedHours = new Set((attributes.closed_hours || {})[day] || []);
    const peak = attributes.weekly_peak;
    const percentAt = (hour) =>
      Math.round(((values[hourLabel(hour)] || 0) / peak) * 100);
    const hasData = HOURS.some((hour) => values[hourLabel(hour)] > 0);

    const describeHour = (hour, prefix) =>
      closedHours.has(hourLabel(hour))
        ? `${prefix} · ${text.closed}`
        : `${prefix} · ${percentAt(hour)}% · ${busynessLevel(percentAt(hour), text)}`;
    const openHours = HOURS.filter((hour) => !closedHours.has(hourLabel(hour)));
    const busiestHour = openHours.length
      ? openHours.reduce((best, hour) => (percentAt(hour) > percentAt(best) ? hour : best))
      : null;
    // The status line names the hovered or tapped hour. Without one it names
    // the current hour today, and the busiest hour on another day.
    this._statusFor = (hour) => {
      if (hour !== null) return describeHour(hour, hourLabel(hour));
      if (isToday) return describeHour(now.hour, text.now);
      if (busiestHour === null || !hasData) return "";
      return `${text.busiest} · ${hourLabel(busiestHour)} · ${percentAt(busiestHour)}%`;
    };

    const dayNames = shortWeekdayNames(this._language);
    const dayButtons = WEEKDAY_NAMES.map(
      (name, index) => `
        <button class="day${name === day ? " chosen" : ""}${name === now.day ? " today" : ""}"
          data-day="${name}" aria-pressed="${name === day}">${escapeHtml(dayNames[index])}</button>`,
    ).join("");

    const bars = HOURS.map((hour) => {
      const label = hourLabel(hour);
      const isClosed = closedHours.has(label);
      const percent = percentAt(hour);
      const classes = ["bar"];
      if (isClosed) classes.push("closed");
      if (isToday && hour === now.hour) classes.push("current");
      if (isToday && hour < now.hour) classes.push("past");
      const height = isClosed ? 0 : percent;
      const description = isClosed ? `${label} ${text.closed}` : `${label} ${percent}%`;
      return `
        <button class="${classes.join(" ")}" data-hour="${hour}"
          aria-label="${escapeHtml(description)}" title="${escapeHtml(description)}">
          <span class="fill" style="height: ${height}%"></span>
        </button>`;
    }).join("");

    const axis = HOURS.map(
      (hour) => `<span>${hour % 3 === 0 ? String(hour).padStart(2, "0") : ""}</span>`,
    ).join("");

    this.shadowRoot.innerHTML = `
      ${STYLE}
      <ha-card>
        <div class="header">
          <div class="title">${escapeHtml(this._title())}</div>
          <div class="days" role="group">${dayButtons}</div>
        </div>
        <div class="status"></div>
        ${
          hasData
            ? `<div class="chart">${bars}</div><div class="axis">${axis}</div>`
            : `<div class="empty">${escapeHtml(text.noDataDay)}</div>`
        }
        <div class="footnote">${escapeHtml(text.footnote)}</div>
      </ha-card>`;

    this.shadowRoot.querySelectorAll(".day").forEach((button) =>
      button.addEventListener("click", () => {
        this._chosenDay = button.dataset.day === now.day ? null : button.dataset.day;
        this._pinnedHour = null;
        this._render();
      }),
    );
    this.shadowRoot.querySelectorAll(".bar").forEach((button) => {
      const hour = Number(button.dataset.hour);
      button.addEventListener("click", () => {
        this._pinnedHour = this._pinnedHour === hour ? null : hour;
        this._render();
      });
      button.addEventListener("pointerenter", (event) => {
        if (event.pointerType === "mouse") this._showHour(hour);
      });
    });
    this.shadowRoot
      .querySelector(".chart")
      ?.addEventListener("pointerleave", () => this._showHour(this._pinnedHour));
    this._showHour(this._pinnedHour);
  }

  // Updates the status line and the outlined bar without rebuilding the card.
  _showHour(hour) {
    this.shadowRoot.querySelector(".status").textContent =
      this._statusFor(hour) || "\u00a0";
    this.shadowRoot.querySelectorAll(".bar").forEach((button) =>
      button.classList.toggle("shown", Number(button.dataset.hour) === hour),
    );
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
  .days { display: flex; gap: 2px; }
  .day {
    border: none;
    border-radius: 999px;
    padding: 4px 8px;
    background: none;
    color: var(--secondary-text-color);
    font: inherit;
    font-size: var(--ha-font-size-s, 12px);
    cursor: pointer;
  }
  .day.today { color: var(--primary-text-color); font-weight: 600; }
  .day.chosen {
    background: var(--primary-color);
    color: var(--text-primary-color, #fff);
  }
  .status {
    margin: 12px 0 8px;
    color: var(--primary-text-color);
    font-size: var(--ha-font-size-m, 14px);
  }
  .chart {
    display: grid;
    grid-template-columns: repeat(24, 1fr);
    align-items: end;
    gap: 2px;
    height: 96px;
  }
  .bar {
    position: relative;
    height: 100%;
    border: none;
    padding: 0;
    background: none;
    cursor: pointer;
    display: flex;
    align-items: flex-end;
  }
  .fill {
    display: block;
    width: 100%;
    min-height: 2px;
    border-radius: 3px 3px 0 0;
    background: var(--primary-color);
    opacity: 0.45;
  }
  .bar.past .fill { opacity: 0.25; }
  .bar.current .fill { opacity: 1; }
  .bar.shown .fill { opacity: 0.85; outline: 2px solid var(--primary-color); outline-offset: 1px; }
  .bar.closed .fill { background: var(--divider-color); opacity: 1; }
  .axis {
    display: grid;
    grid-template-columns: repeat(24, 1fr);
    gap: 2px;
    margin-top: 4px;
    color: var(--secondary-text-color);
    font-size: var(--ha-font-size-xs, 10px);
  }
  .axis span { overflow: visible; white-space: nowrap; }
  .empty, .footnote {
    color: var(--secondary-text-color);
    font-size: var(--ha-font-size-s, 12px);
  }
  .empty { padding: 24px 0; text-align: center; }
  .footnote { margin-top: 8px; }
</style>`;

// The integration loads this module early, before the dashboard code. A card
// defined that early was not found by the dashboard on Home Assistant
// 2026.9.3 ("Custom element doesn't exist"), so wait for the dashboard first.
await customElements.whenDefined("ha-panel-lovelace");

if (!customElements.get(CARD_TYPE)) {
  customElements.define(CARD_TYPE, BasicFitBusynessCard);
  window.customCards = window.customCards || [];
  window.customCards.push({
    type: CARD_TYPE,
    name: "Basic-Fit club busyness",
    description: "Typical busyness for every hour of a day at a Basic-Fit club.",
    preview: false,
    documentationURL: "https://github.com/abovecolin/HA-Basic-Fit#busyness-card",
  });
}
