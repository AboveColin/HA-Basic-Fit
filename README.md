# Basic-Fit for Home Assistant

A custom [Home Assistant](https://www.home-assistant.io/) integration for
[Basic-Fit](https://www.basic-fit.com/) gym memberships. It reads your check-ins,
membership details, in-club body measurements and badges, and adds a calendar of
every gym visit.

The integration signs in with your own Basic-Fit account and talks to the same
backend the official app uses. After a one-time browser login it keeps itself
signed in. No scraping, no add-ons, no third-party services.

## What you get

- Visit sensors: this month, this year, all-time, and a timestamp of your last
  check-in.
- A calendar with every check-in as an event, so automations can act on your
  training history.
- Membership type and home club, plus an outstanding-balance problem sensor if
  your account owes anything.
- Body measurements from the in-club InBody scale linked to your account:
  weight, body fat, muscle mass, body water and bone mass.
- A visit streak and a count of the badges you have earned.
- Your invoices, with a dashboard card to view or download each PDF. See
  [Invoices](#invoices).
- Expected busyness for the clubs you follow, with or without an account. See
  [Club busyness](#club-busyness).

## Entities

| Entity | Platform | Notes |
| --- | --- | --- |
| Visits this month | sensor | Resets at the start of each month |
| Visits this year | sensor | Resets at the start of each year |
| Total visits | sensor | All-time count from the activity history |
| Last visit | sensor | Timestamp of the most recent check-in |
| Visit streak | sensor | Consecutive weeks with at least one visit |
| Member since | sensor | Membership start date |
| Membership type | sensor | |
| Home club | sensor | |
| Weight | sensor | From the in-club InBody scale, when available |
| Body fat | sensor | From the in-club InBody scale, when available |
| Muscle mass | sensor | From the in-club InBody scale, when available |
| Body water | sensor | From the in-club InBody scale, when available |
| Bone mass | sensor | From the in-club InBody scale, when available |
| Badges | sensor | Unknown, not zero, when the badges endpoint fails |
| Outstanding balance | binary_sensor | Diagnostic; on when the membership has a debt |
| Latest invoice | sensor | Amount of the most recent invoice; see [Invoices](#invoices) |
| Latest invoice date | sensor | Changes when a new invoice appears |
| Gym visits | calendar | Every check-in as a one-hour event |

Followed clubs add their own entities; see [Club busyness](#club-busyness).

## Requirements

- Home Assistant 2024.11.0 or newer.
- [HACS](https://hacs.xyz/), for the recommended install.
- A Basic-Fit account you can sign in to in a normal web browser.

## Installation

### HACS

1. In HACS, open the three-dot menu, choose **Custom repositories**, add
   `https://github.com/abovecolin/HA-Basic-Fit` and pick the **Integration**
   category.
2. Search for **Basic-Fit** in HACS and install it.
3. Restart Home Assistant.

### Manual

Copy `custom_components/basic_fit` into your Home Assistant
`config/custom_components/` directory and restart.

## Setup

Basic-Fit's login page runs a bot-protection challenge that Home Assistant
cannot complete, so you log in once in your own browser and hand back the
redirect address.

1. Go to **Settings**, **Devices & Services**, **Add Integration**, search
   for **Basic-Fit** and choose **Basic-Fit account**.
2. Open the **Sign in to Basic-Fit** link that appears and log in as usual.
3. The browser then redirects to an address starting with
   `com.basicfit.trainingapp:/oauthredirect?...`, which will not load. Copy the
   full address from the address bar.
4. Paste it back into Home Assistant.

Home Assistant exchanges that address for a token, stores it, and refreshes it
in the background. If the login expires you get a **Reconfigure** prompt that
repeats the same step. Your Basic-Fit password never reaches Home Assistant.

## Invoices

An account entry lists every invoice Basic-Fit offers as a PDF. The integration
ships a dashboard card for them: choose a year, then view or download an
invoice. The card loads with the integration; there is nothing to install.

Edit a dashboard, choose **Add card** and search for **Basic-Fit invoices**, or
add it in YAML:

```yaml
type: custom:basic-fit-invoices-card
entity: sensor.basic_fit_latest_invoice
```

`title` is optional and replaces the card title.

The **Latest invoice** sensor holds the list in its `invoices` attribute, most
recent first. Each invoice has a `date`, an `amount`, a `description` and a
`pdf_path`. The attribute is not written to the recorder.

To act on a new invoice, trigger on **Latest invoice date**. The amount is often
the same as last time, so that sensor may not change:

```yaml
triggers:
  - trigger: state
    entity_id: sensor.basic_fit_latest_invoice_date
    not_from: [unknown, unavailable]
    not_to: [unknown, unavailable]
actions:
  - action: notify.notify
    data:
      message: >-
        New Basic-Fit invoice:
        {{ states('sensor.basic_fit_latest_invoice', with_unit=True) }}
```

Things to know:

- **Every user of your Home Assistant who can log in can open the invoices.** A
  PDF can hold your name, address and bank details. The PDF links need a login,
  and the links the card makes expire after 30 seconds.
- The PDFs are not stored in Home Assistant. Each view or download fetches the
  file from Basic-Fit.
- There is no paid or unpaid status, because Basic-Fit does not reliably link a
  payment to its invoice. Use the **Outstanding balance** sensor for that.
- The list is fetched every 12 hours, and every 30 minutes after a failure.
- The invoices come from the member portal, `my.basic-fit.com`, which the app
  opens for payments. It signs in with the login you already gave. The portal
  only answers clients that look like a browser, so these requests present
  themselves as Chrome. If Basic-Fit blocks them, the invoice sensors stop
  updating and the rest of the integration keeps working.

## Club busyness

Basic-Fit publishes a typical weekly busyness profile for each club: one number
for every hour of every weekday. The integration turns that profile into
sensors for the clubs you follow.

The profile describes a typical week. It is not a live count of the people in
the club, and it does not change when the club is busier or quieter than usual.
The sensor names say "expected" for that reason.

### Without an account

Club busyness reads Basic-Fit's public club data and needs no Basic-Fit
account. Go to **Settings**, **Devices & Services**, **Add Integration**,
search for **Basic-Fit** and choose **Club busyness only**. Search for a city,
a club name or a postcode, then choose one or more clubs from the results.

### With an account

An account entry follows your home club by default, when the home club in your
membership matches a club in Basic-Fit's club data. If it does not match, the
entry follows no club until you add one.

### Choosing clubs

Open the integration entry and choose **Configure**. Clear a club to stop
following it, or enter a city, a club name or a postcode to add clubs. A club
you stop following is removed together with its device and entities. The
entities of the other clubs stay available during the change.

### Entities

Each followed club gets its own device with these entities:

| Entity | Platform | Notes |
| --- | --- | --- |
| Expected busyness | sensor | This hour's typical value as a percentage of the club's busiest hour of the week |
| Busiest hour today | sensor | The busiest of today's remaining hours, such as `18:00`; unknown when none are left |
| Quietest hour today | sensor | The quietest of today's remaining hours that the club is open, ignoring hours with a value of 0 |
| Open | binary_sensor | On while the club's published opening hours include the current time |

The expected busyness sensor has these attributes:

- `typical_value`: the raw profile value for the current hour. Basic-Fit does
  not document its unit. It may be an average number of check-ins, but that is
  not verified.
- `weekly_peak`: the highest raw value in the week, which counts as 100%.
- `today`: the raw value for every hour of today, keyed `"00:00"` to `"23:00"`.
- `week`: the same for every weekday, keyed `monday` to `sunday`.
- `closed_hours`: for every weekday, the hours the club is closed all hour
  long by its published opening hours. Empty when Basic-Fit publishes none.
- `source`: always `typical weekly profile`.

`today`, `week` and `closed_hours` are not written to the recorder.

The busiest and quietest hour sensors show the hour as `HH:00`. Their
`starts_at` attribute holds the start of that hour as a timestamp, for
automations, and `expected_busyness` holds the percentage for that hour. The open sensor has `closure_type` and
`reopen_date` attributes, copied from Basic-Fit's club data.

The club data is fetched every 6 hours. The sensors recompute their state at
the start of every hour, and the open sensor every minute, without calling
Basic-Fit.

### Busyness card

The integration ships a dashboard card that shows the expected busyness for
every hour of a day as bars. It highlights the current hour, greys out the
hours the club is closed, and has a button for each weekday. Hover over or tap
a bar to see its percentage. The card loads with the integration; there is
nothing to install.

Edit a dashboard, choose **Add card** and search for **Basic-Fit club
busyness**, or add it in YAML:

```yaml
type: custom:basic-fit-busyness-card
entity: sensor.basic_fit_your_club_expected_busyness
```

`entity` must be a club's expected busyness sensor. `title` is optional and
replaces the club name.

### Markdown card

A built-in Markdown card can show today's hours as a table, for example on a
dashboard that should only use built-in cards. Replace the sensor in the first
line:

```jinja
{%- set sensor = 'sensor.basic_fit_your_club_expected_busyness' %}
{%- set peak = state_attr(sensor, 'weekly_peak') %}
{%- set day = ['monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday', 'sunday'][now().weekday()] %}
{%- set closed = (state_attr(sensor, 'closed_hours') or {}).get(day, []) %}
| Hour | Expected | |
| :-- | :-- | --: |
{%- for hour, value in state_attr(sensor, 'today').items() %}
{%- set percent = (value / peak * 100) | round | int %}
{%- set bar = 'closed' if hour in closed else '█' * (percent // 5) %}
{%- if hour[:2] | int == now().hour %}
| **{{ hour }}** | **{{ bar }}** | **{{ percent }}%** |
{%- else %}
| {{ hour }} | {{ bar }} | {{ percent }}% |
{%- endif %}
{%- endfor %}
```

The current hour is shown in bold.

### Time zone

The profile hours and the opening hours carry no time zone. Every Basic-Fit country (the
Netherlands, Belgium, France, Spain, Luxembourg and Germany) uses Central
European Time, so the integration reads both as Home Assistant's local time. If your Home Assistant uses another time zone, the hours are
shifted by the difference.

## The library

All the API work lives in the standalone
[`basicfit`](https://github.com/abovecolin/basicfit) package, which this
integration requires. It does the PKCE login, the rotating token refresh, and
the membership, activity, body-measurement, badge, invoice and club endpoints. You can
use it outside Home Assistant.

## Contributing

Open an issue or a pull request on the
[repository](https://github.com/abovecolin/HA-Basic-Fit).

## Disclaimer

This is an unofficial, community-built integration. It is not affiliated with
or supported by Basic-Fit, and "Basic-Fit" is a trademark of its owner. Use it
with your own account, at your own risk.

## Supporting the project

This project is free and stays free. If it is useful to you, you can support its
development through [GitHub Sponsors](https://github.com/sponsors/AboveColin).
Sponsorship is voluntary and unlocks nothing: every feature, fix and security
update ships in the public release.

## License

MIT.
