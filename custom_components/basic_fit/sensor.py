"""Sensor platform for the Basic-Fit integration."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any

from basicfit import Club, ClubBusyness, Invoice
from basicfit.models import WEEKDAY_NAMES
from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import PERCENTAGE, UnitOfMass
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.util import dt as dt_util

from . import BasicFitDataUpdateCoordinator
from .clubs import BasicFitClubCoordinator
from .const import DOMAIN
from .entity import (
    BasicFitClubEntity,
    BasicFitEntity,
    BasicFitInvoiceEntity,
    async_add_club_entities,
)
from .invoices import BasicFitInvoiceCoordinator, invoice_pdf_path


def _latest_measurement(data: dict) -> Any:
    measurements = (data or {}).get("measurements") or []
    return measurements[0] if measurements else None


def _last_visit_time(data: dict) -> datetime | None:
    last = (data.get("stats") or {}).get("last_visit")
    if last is None:
        return None
    raw = last.start_time or last.date
    if not raw:
        return None
    parsed = dt_util.parse_datetime(str(raw))
    if parsed is None:
        day = dt_util.parse_date(str(raw))
        if day is None:
            return None
        parsed = datetime(day.year, day.month, day.day)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=dt_util.DEFAULT_TIME_ZONE)
    return parsed


@dataclass(frozen=True, kw_only=True)
class BasicFitSensorDescription(SensorEntityDescription):
    """Describes a Basic-Fit sensor and how to read its value."""

    value_fn: Callable[[dict], Any]
    attr_fn: Callable[[dict], dict[str, Any]] | None = None


def _total_visits_attrs(data: dict) -> dict[str, Any]:
    """Extra attributes explaining what the all-time total does (and doesn't) cover."""
    stats = data.get("stats") or {}
    return {
        "earliest_recorded_visit": stats.get("earliest_visit"),
        "note": (
            "Counts every gym visit in Basic-Fit's activity history. This can be "
            "lower than the lifetime total shown in the Basic-Fit app, which also "
            "includes check-ins from before the activity feed started recording them."
        ),
    }


def _badge_count(data: dict) -> int | None:
    badges = data.get("badges")
    return len(badges) if badges is not None else None


def _member_since_time(data: dict) -> datetime | None:
    raw = getattr(data.get("member"), "member_since", None)
    if not raw:
        return None
    parsed = dt_util.parse_datetime(str(raw))
    if parsed is None:
        day = dt_util.parse_date(str(raw))
        if day is None:
            return None
        parsed = datetime(day.year, day.month, day.day)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=dt_util.DEFAULT_TIME_ZONE)
    return parsed


def _streak_attrs(data: dict) -> dict[str, Any]:
    streak = data.get("streak")
    if streak is None:
        return {}
    return {
        "next_badge_at": getattr(streak, "next_badge_at", None),
        "last_increment": getattr(streak, "last_increment", None),
    }


def _membership_attrs(data: dict) -> dict[str, Any]:
    member = data.get("member")
    if member is None:
        return {}
    raw = getattr(member, "raw", {}) or {}
    return {
        "add_ons": getattr(member, "add_ons", []) or [],
        "access_method": raw.get("accessMethod"),
        "can_invite_friend": raw.get("canInviteFriend"),
        "can_unfreeze": raw.get("canUnfreeze"),
        "restricted_entry_time": raw.get("restrictedEntryTime"),
        "member_since": getattr(member, "member_since", None),
    }


SENSORS: tuple[BasicFitSensorDescription, ...] = (
    BasicFitSensorDescription(
        key="visits_this_month",
        translation_key="visits_this_month",
        icon="mdi:calendar-month",
        state_class=SensorStateClass.TOTAL,
        native_unit_of_measurement="visits",
        value_fn=lambda d: (d.get("stats") or {}).get("visits_this_month"),
    ),
    BasicFitSensorDescription(
        key="visits_this_year",
        translation_key="visits_this_year",
        icon="mdi:calendar-star",
        state_class=SensorStateClass.TOTAL,
        native_unit_of_measurement="visits",
        value_fn=lambda d: (d.get("stats") or {}).get("visits_this_year"),
    ),
    BasicFitSensorDescription(
        key="visits_total",
        translation_key="visits_total",
        icon="mdi:counter",
        state_class=SensorStateClass.TOTAL,
        native_unit_of_measurement="visits",
        value_fn=lambda d: (d.get("stats") or {}).get("visits_total"),
        attr_fn=_total_visits_attrs,
    ),
    BasicFitSensorDescription(
        key="last_visit",
        translation_key="last_visit",
        icon="mdi:dumbbell",
        device_class=SensorDeviceClass.TIMESTAMP,
        value_fn=_last_visit_time,
    ),
    BasicFitSensorDescription(
        key="visit_streak",
        translation_key="visit_streak",
        icon="mdi:fire",
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement="weeks",
        value_fn=lambda d: getattr(d.get("streak"), "weeks", None),
        attr_fn=_streak_attrs,
    ),
    BasicFitSensorDescription(
        key="member_since",
        translation_key="member_since",
        icon="mdi:calendar-account",
        device_class=SensorDeviceClass.TIMESTAMP,
        value_fn=_member_since_time,
    ),
    BasicFitSensorDescription(
        key="membership_type",
        translation_key="membership_type",
        icon="mdi:card-account-details",
        value_fn=lambda d: getattr(d.get("member"), "membership_type", None),
        attr_fn=_membership_attrs,
    ),
    BasicFitSensorDescription(
        key="home_club",
        translation_key="home_club",
        icon="mdi:map-marker",
        value_fn=lambda d: getattr(d.get("member"), "home_club", None),
    ),
    BasicFitSensorDescription(
        key="weight",
        translation_key="weight",
        device_class=SensorDeviceClass.WEIGHT,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfMass.KILOGRAMS,
        value_fn=lambda d: getattr(_latest_measurement(d), "weight", None),
    ),
    BasicFitSensorDescription(
        key="body_fat",
        translation_key="body_fat",
        icon="mdi:water-percent",
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=PERCENTAGE,
        value_fn=lambda d: getattr(_latest_measurement(d), "fat", None),
    ),
    BasicFitSensorDescription(
        key="muscle_mass",
        translation_key="muscle_mass",
        icon="mdi:arm-flex",
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=PERCENTAGE,
        value_fn=lambda d: getattr(_latest_measurement(d), "muscle", None),
    ),
    BasicFitSensorDescription(
        key="body_water",
        translation_key="body_water",
        icon="mdi:cup-water",
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=PERCENTAGE,
        value_fn=lambda d: getattr(_latest_measurement(d), "water", None),
    ),
    BasicFitSensorDescription(
        key="bone_mass",
        translation_key="bone_mass",
        icon="mdi:bone",
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=PERCENTAGE,
        value_fn=lambda d: getattr(_latest_measurement(d), "bone", None),
    ),
    BasicFitSensorDescription(
        key="badges",
        translation_key="badges",
        icon="mdi:trophy",
        state_class=SensorStateClass.TOTAL,
        native_unit_of_measurement="badges",
        value_fn=_badge_count,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the Basic-Fit sensors."""
    entry_data = hass.data[DOMAIN][config_entry.entry_id]
    coordinator: BasicFitDataUpdateCoordinator | None = entry_data.get("coordinator")
    if coordinator is not None:
        invoice_coordinator: BasicFitInvoiceCoordinator = entry_data[
            "invoice_coordinator"
        ]
        async_add_entities(
            [
                *(
                    BasicFitSensor(coordinator, config_entry.entry_id, description)
                    for description in SENSORS
                ),
                LatestInvoiceSensor(invoice_coordinator, config_entry.entry_id),
                LatestInvoiceDateSensor(invoice_coordinator, config_entry.entry_id),
            ]
        )

    club_coordinator: BasicFitClubCoordinator = entry_data["club_coordinator"]
    async_add_club_entities(
        config_entry,
        club_coordinator,
        async_add_entities,
        lambda club_id: (
            sensor_class(club_coordinator, config_entry.entry_id, club_id)
            for sensor_class in (
                ExpectedBusynessSensor,
                BusiestHourTodaySensor,
                QuietestHourTodaySensor,
            )
        ),
    )


class BasicFitSensor(BasicFitEntity, SensorEntity):
    """A single Basic-Fit sensor."""

    entity_description: BasicFitSensorDescription

    def __init__(
        self,
        coordinator: BasicFitDataUpdateCoordinator,
        entry_id: str,
        description: BasicFitSensorDescription,
    ) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator, entry_id, description.key)
        self.entity_description = description

    @property
    def native_value(self) -> Any:
        """Return the current value."""
        return self.entity_description.value_fn(self.coordinator.data or {})

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """Return extra attributes, if the description defines any."""
        if self.entity_description.attr_fn is None:
            return None
        return self.entity_description.attr_fn(self.coordinator.data or {})


class BasicFitInvoiceSensor(BasicFitInvoiceEntity, SensorEntity):
    """A sensor about the most recent invoice."""

    @property
    def _latest_invoice(self) -> Invoice | None:
        invoices = self.coordinator.data
        return invoices[0] if invoices else None


class LatestInvoiceSensor(BasicFitInvoiceSensor):
    """The amount of the most recent invoice, with every invoice as attribute."""

    _attr_translation_key = "latest_invoice"
    _attr_icon = "mdi:file-document-outline"
    _attr_device_class = SensorDeviceClass.MONETARY
    # Every Basic-Fit country uses the euro.
    _attr_native_unit_of_measurement = "EUR"
    _unrecorded_attributes = frozenset({"invoices"})

    def __init__(self, coordinator: BasicFitInvoiceCoordinator, entry_id: str) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator, entry_id, "latest_invoice")

    @property
    def native_value(self) -> float | None:
        """Return what the member is charged."""
        invoice = self._latest_invoice
        return invoice.amount if invoice else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return every invoice, most recent first, for the invoices card."""
        return {
            "invoices": [
                {
                    "date": invoice.date.isoformat(),
                    "amount": invoice.amount,
                    "description": invoice.description,
                    "pdf_path": invoice_pdf_path(self._entry_id, invoice),
                }
                for invoice in self.coordinator.data or []
            ]
        }


class LatestInvoiceDateSensor(BasicFitInvoiceSensor):
    """The date of the most recent invoice.

    Automations trigger on this one: the amount is often the same as last time.
    """

    _attr_translation_key = "latest_invoice_date"
    _attr_icon = "mdi:calendar-clock"
    _attr_device_class = SensorDeviceClass.DATE

    def __init__(self, coordinator: BasicFitInvoiceCoordinator, entry_id: str) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator, entry_id, "latest_invoice_date")

    @property
    def native_value(self) -> date | None:
        """Return the invoice date."""
        invoice = self._latest_invoice
        return invoice.date if invoice else None


def _hour_start_today(now: datetime, hour: int) -> datetime:
    """Return the start of the given hour on the day of ``now``."""
    return now.replace(hour=hour, minute=0, second=0, microsecond=0)


def _hour_label(hour: int) -> str:
    """Return the "HH:00" label used as a key in the hourly attributes."""
    return f"{hour:02d}:00"


def _hourly_values(busyness: ClubBusyness, weekday: int) -> dict[str, int]:
    """Return one weekday's profile as {"HH:00": value}."""
    return {_hour_label(hour): value for hour, value in busyness.day(weekday)}


def _is_open_during_hour(club: Club, hour_start: datetime) -> bool | None:
    """Return True when the club is open at any time in the hour."""
    first_minute = club.is_open_at(hour_start)
    last_minute = club.is_open_at(hour_start.replace(minute=59))
    if first_minute is None or last_minute is None:
        return None
    return first_minute or last_minute


def _closed_hours_this_week(club: Club, now: datetime) -> dict[str, list[str]]:
    """Return the hours each weekday that the club is closed all hour long.

    The result is empty when Basic-Fit publishes no opening hours.
    """
    monday = _hour_start_today(now, 0) - timedelta(days=now.weekday())
    closed_hours: dict[str, list[str]] = {}
    for weekday, day_name in enumerate(WEEKDAY_NAMES):
        day_start = monday + timedelta(days=weekday)
        closed_on_day: list[str] = []
        for hour in range(24):
            is_open = _is_open_during_hour(club, day_start.replace(hour=hour))
            if is_open is None:
                return {}
            if not is_open:
                closed_on_day.append(_hour_label(hour))
        closed_hours[day_name] = closed_on_day
    return closed_hours


class BasicFitClubBusynessSensor(BasicFitClubEntity, SensorEntity):
    """A sensor derived from a club's typical weekly busyness profile."""

    @property
    def _busyness(self) -> ClubBusyness | None:
        """Return the club's busyness profile, or None when it has none."""
        club = self._club
        return club.busyness_profile if club is not None else None


class ExpectedBusynessSensor(BasicFitClubBusynessSensor):
    """Expected busyness this hour, as a percentage of the club's weekly peak."""

    _attr_translation_key = "expected_busyness"
    _attr_icon = "mdi:account-group"
    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_state_class = SensorStateClass.MEASUREMENT
    # The hourly tables are for dashboards; recording them every hour would
    # store the same week again and again.
    _unrecorded_attributes = frozenset({"today", "week", "closed_hours"})

    def __init__(
        self, coordinator: BasicFitClubCoordinator, entry_id: str, club_id: str
    ) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator, entry_id, club_id, "expected_busyness")

    @property
    def native_value(self) -> float | None:
        """Return the expected busyness for the current hour."""
        busyness = self._busyness
        if busyness is None:
            return None
        return busyness.relative_at(dt_util.now())

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """Return the raw profile values behind the percentage."""
        club = self._club
        busyness = self._busyness
        if club is None or busyness is None:
            return None
        now = dt_util.now()
        return {
            "typical_value": busyness.value_at(now),
            "weekly_peak": busyness.weekly_peak,
            "today": _hourly_values(busyness, now.weekday()),
            "week": {
                day_name: _hourly_values(busyness, weekday)
                for weekday, day_name in enumerate(WEEKDAY_NAMES)
            },
            "closed_hours": _closed_hours_this_week(club, now),
            "source": "typical weekly profile",
        }


class BasicFitClubHourSensor(BasicFitClubBusynessSensor):
    """One of today's remaining hours, picked from the profile, as "HH:00".

    The state is a clock time rather than a timestamp, because Home Assistant
    shows a timestamp as "in 10 hours". The ``starts_at`` attribute holds the
    timestamp for automations.
    """

    def _pick_hour(self, busyness: ClubBusyness, now: datetime) -> int | None:
        """Return the hour this sensor reports, or None when no hour is left."""
        raise NotImplementedError

    def _hour_start(self) -> datetime | None:
        busyness = self._busyness
        if busyness is None:
            return None
        now = dt_util.now()
        hour = self._pick_hour(busyness, now)
        return _hour_start_today(now, hour) if hour is not None else None

    @property
    def native_value(self) -> str | None:
        """Return the picked hour today as "HH:00"."""
        hour_start = self._hour_start()
        return _hour_label(hour_start.hour) if hour_start is not None else None

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """Return when the picked hour starts and its expected busyness."""
        hour_start = self._hour_start()
        busyness = self._busyness
        if hour_start is None or busyness is None:
            return None
        return {
            "starts_at": hour_start.isoformat(),
            "expected_busyness": busyness.relative_at(hour_start),
        }


class BusiestHourTodaySensor(BasicFitClubHourSensor):
    """The busiest of today's remaining hours."""

    _attr_translation_key = "busiest_hour_today"
    _attr_icon = "mdi:account-multiple-plus"

    def __init__(
        self, coordinator: BasicFitClubCoordinator, entry_id: str, club_id: str
    ) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator, entry_id, club_id, "busiest_hour_today")

    def _pick_hour(self, busyness: ClubBusyness, now: datetime) -> int | None:
        return busyness.busiest_hour(now)


class QuietestHourTodaySensor(BasicFitClubHourSensor):
    """The quietest of today's remaining hours that the club is open.

    The profile often has low values just before opening or after closing.
    """

    _attr_translation_key = "quietest_hour_today"
    _attr_icon = "mdi:account-outline"

    def __init__(
        self, coordinator: BasicFitClubCoordinator, entry_id: str, club_id: str
    ) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator, entry_id, club_id, "quietest_hour_today")

    def _pick_hour(self, busyness: ClubBusyness, now: datetime) -> int | None:
        club = self._club
        if club is None:
            return None
        remaining_values = {
            hour: value
            for hour, value in busyness.day(now.weekday())
            if hour >= now.hour
            and value > 0
            # None means that Basic-Fit publishes no opening hours.
            and _is_open_during_hour(club, _hour_start_today(now, hour)) is not False
        }
        return min(remaining_values, key=remaining_values.__getitem__, default=None)
