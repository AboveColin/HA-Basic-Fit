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
you stop following is removed together with its device and entities.

### Entities

Each followed club gets its own device with these entities:

| Entity | Platform | Notes |
| --- | --- | --- |
| Expected busyness | sensor | This hour's typical value as a percentage of the club's busiest hour of the week |
| Busiest hour today | sensor | Start of the busiest of today's remaining hours, unknown when none are left |
| Quietest hour today | sensor | Start of the quietest of today's remaining hours, ignoring hours with a value of 0 |
| Open | binary_sensor | On while the club's published opening hours include the current time |

The expected busyness sensor has these attributes:

- `typical_value`: the raw profile value for the current hour. Basic-Fit does
  not document its unit. It may be an average number of check-ins, but that is
  not verified.
- `weekly_peak`: the highest raw value in the week, which counts as 100%.
- `today`: the raw value for every hour of today.
- `source`: always `typical weekly profile`.

The busiest and quietest hour sensors have an `expected_busyness` attribute
with the percentage for that hour. The open sensor has `closure_type` and
`reopen_date` attributes, copied from Basic-Fit's club data.

The club data is fetched every 6 hours. The sensors recompute their state at
the start of every hour, and the open sensor every minute, without calling
Basic-Fit.

### Time zone

The profile hours and the opening hours carry no time zone. Every Basic-Fit country (the
Netherlands, Belgium, France, Spain, Luxembourg and Germany) uses Central
European Time, so the integration reads both as Home Assistant's local time. If your Home Assistant uses another time zone, the hours are
shifted by the difference.

## The library

All the API work lives in the standalone
[`basicfit`](https://github.com/abovecolin/basicfit) package, which this
integration requires. It does the PKCE login, the rotating token refresh, and
the membership, activity, body-measurement, badge and club endpoints. You can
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
