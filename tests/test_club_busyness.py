"""Club busyness: the club-only setup, the club sensors and the followed clubs.

The club data below is made up. The time is frozen at Wednesday 2026-12-02
10:30 in Europe/Amsterdam.
"""

from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
from basicfit import Club
from freezegun.api import FrozenDateTimeFactory
from homeassistant import config_entries
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)

from custom_components.basic_fit.const import (
    CONF_CLUBS,
    CONF_ENTRY_TYPE,
    CONF_REFRESH_TOKEN,
    CONF_SEARCH,
    DOMAIN,
    ENTRY_TYPE_CLUBS,
)
from custom_components.basic_fit.diagnostics import async_get_config_entry_diagnostics
from custom_components.basic_fit.system_health import async_check_api_health

FROZEN_UTC = "2026-12-02 09:30:00+00:00"

# Wednesday's profile; the weekly peak is 80 at 18:00.
WEDNESDAY = {7: 10, 8: 20, 9: 30, 10: 40, 11: 25, 12: 5, 13: 0, 18: 80, 22: 0}


def _club(club_id: str, name: str, city: str) -> Club:
    return Club.from_api(
        {
            "sys": {"id": f"sys-{club_id}"},
            "clubId": club_id,
            "name": name,
            "city": city,
            "closed": False,
            "closureType": None,
            "reopenDate": None,
            "busynessData": {
                "wednesday": {str(hour): value for hour, value in WEDNESDAY.items()}
            },
            "hours": {
                "wednesday": {"openIntervals": [{"start": "06:00", "end": "22:00"}]}
            },
        }
    )


UTRECHT = _club("CLUB-A", "Basic-Fit Utrecht Test", "Utrecht")
AMSTERDAM = _club("CLUB-B", "Basic-Fit Amsterdam Test", "Amsterdam")
CLUBS_BY_ID = {club.club_id: club for club in (UTRECHT, AMSTERDAM)}


@pytest.fixture
async def amsterdam_time(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    """Run the test on Wednesday 10:30 Amsterdam time."""
    await hass.config.async_set_time_zone("Europe/Amsterdam")
    freezer.move_to(FROZEN_UTC)


@pytest.fixture
def known_clubs(content_client: AsyncMock) -> AsyncMock:
    """Let the club-data client return the two test clubs."""

    async def get_club(club_id=None, kp_number=None):
        return CLUBS_BY_ID.get(club_id)

    content_client.get_club.side_effect = get_club
    content_client.search_clubs.return_value = [UTRECHT, AMSTERDAM]
    return content_client


async def _setup_club_only_entry(
    hass: HomeAssistant, club_ids: list[str]
) -> MockConfigEntry:
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="club_busyness",
        title="Basic-Fit Utrecht Test",
        data={CONF_ENTRY_TYPE: ENTRY_TYPE_CLUBS},
        options={CONF_CLUBS: club_ids},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


def _club_device(
    hass: HomeAssistant, entry_id: str, club_id: str
) -> dr.DeviceEntry | None:
    devices = dr.async_get(hass).async_get_devices(
        identifiers={(DOMAIN, f"club_{club_id}")}, config_entry_id=entry_id
    )
    return devices[0] if devices else None


def _entity_id(hass: HomeAssistant, platform: str, unique_id: str) -> str | None:
    return er.async_get(hass).async_get_entity_id(platform, DOMAIN, unique_id)


async def test_club_only_config_flow_creates_entry(
    hass: HomeAssistant, enable_custom_integrations: None, known_clubs: AsyncMock
) -> None:
    """The menu leads to a search and a multi-select; no account is involved."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    assert result["type"] is FlowResultType.MENU
    assert result["menu_options"] == ["account", "clubs"]

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"next_step_id": "clubs"}
    )
    assert result["step_id"] == "clubs"

    with patch("custom_components.basic_fit.async_setup_entry", return_value=True):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_SEARCH: " Utrecht "}
        )
        assert result["step_id"] == "clubs_select"
        known_clubs.search_clubs.assert_awaited_once_with("Utrecht", limit=50)

        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_CLUBS: ["CLUB-A", "CLUB-B"]}
        )

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Basic-Fit Utrecht Test"
    assert result["data"] == {CONF_ENTRY_TYPE: ENTRY_TYPE_CLUBS}
    assert result["options"] == {CONF_CLUBS: ["CLUB-A", "CLUB-B"]}


async def test_club_search_without_results_shows_error(
    hass: HomeAssistant, enable_custom_integrations: None, content_client: AsyncMock
) -> None:
    """A search that matches nothing stays on the search form."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"next_step_id": "clubs"}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_SEARCH: "Nowhere"}
    )
    assert result["step_id"] == "clubs"
    assert result["errors"] == {"base": "no_clubs_found"}


async def test_club_sensor_values(
    hass: HomeAssistant,
    enable_custom_integrations: None,
    known_clubs: AsyncMock,
    amsterdam_time: None,
) -> None:
    """At 10:30 the club is at 50% of its weekly peak and open."""
    entry = await _setup_club_only_entry(hass, ["CLUB-A"])
    prefix = f"{entry.entry_id}_club_CLUB-A"

    busyness = hass.states.get(
        _entity_id(hass, "sensor", f"{prefix}_expected_busyness")
    )
    assert busyness.state == "50.0"
    assert busyness.attributes["unit_of_measurement"] == "%"
    assert busyness.attributes["typical_value"] == 40
    assert busyness.attributes["weekly_peak"] == 80
    assert busyness.attributes["today"]["18:00"] == 80
    assert busyness.attributes["week"]["wednesday"] == busyness.attributes["today"]
    assert busyness.attributes["week"]["monday"] == {}
    assert busyness.attributes["source"] == "typical weekly profile"
    # Open 06:00-22:00 on Wednesday; no opening hours on the other days.
    assert busyness.attributes["closed_hours"]["wednesday"] == [
        "00:00", "01:00", "02:00", "03:00", "04:00", "05:00", "22:00", "23:00"
    ]  # fmt: skip
    assert len(busyness.attributes["closed_hours"]["monday"]) == 24

    busiest = hass.states.get(
        _entity_id(hass, "sensor", f"{prefix}_busiest_hour_today")
    )
    assert busiest.state == "18:00"
    expected_busiest = dt_util.now().replace(hour=18, minute=0, second=0, microsecond=0)
    assert dt_util.parse_datetime(busiest.attributes["starts_at"]) == expected_busiest
    assert busiest.attributes["expected_busyness"] == 100.0

    quietest = hass.states.get(
        _entity_id(hass, "sensor", f"{prefix}_quietest_hour_today")
    )
    assert quietest.state == "12:00"
    assert quietest.attributes["expected_busyness"] == 6.2

    is_open = hass.states.get(_entity_id(hass, "binary_sensor", f"{prefix}_open"))
    assert is_open.state == "on"

    device = _club_device(hass, entry.entry_id, "CLUB-A")
    assert device is not None
    assert device.name == "Basic-Fit Utrecht Test"
    assert device.entry_type is dr.DeviceEntryType.SERVICE


async def test_club_sensors_follow_the_clock(
    hass: HomeAssistant,
    enable_custom_integrations: None,
    known_clubs: AsyncMock,
    amsterdam_time: None,
    freezer: FrozenDateTimeFactory,
) -> None:
    """The state follows the clock without an API call; the club closes at 22:00."""
    entry = await _setup_club_only_entry(hass, ["CLUB-A"])
    prefix = f"{entry.entry_id}_club_CLUB-A"
    busyness_id = _entity_id(hass, "sensor", f"{prefix}_expected_busyness")
    calls_before = known_clubs.get_club.await_count

    freezer.move_to("2026-12-02 10:00:00+00:00")  # 11:00 in Amsterdam
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert hass.states.get(busyness_id).state == "31.2"
    assert known_clubs.get_club.await_count == calls_before

    freezer.move_to("2026-12-02 21:00:00+00:00")  # 22:00 in Amsterdam
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert hass.states.get(busyness_id).state == "0.0"
    is_open = hass.states.get(_entity_id(hass, "binary_sensor", f"{prefix}_open"))
    assert is_open.state == "off"
    quietest = hass.states.get(
        _entity_id(hass, "sensor", f"{prefix}_quietest_hour_today")
    )
    assert quietest.state == "unknown"


@pytest.mark.parametrize(
    ("has_opening_hours", "expected"), [(True, "12:00"), (False, "22:00")]
)
async def test_the_quietest_hour_is_one_that_the_club_is_open(
    hass: HomeAssistant,
    enable_custom_integrations: None,
    known_clubs: AsyncMock,
    amsterdam_time: None,
    has_opening_hours: bool,
    expected: str,
) -> None:
    """A low value after closing time (22:00) is not an hour to train."""
    club = _club("CLUB-A", "Basic-Fit Utrecht Test", "Utrecht")
    assert club.busyness is not None
    club.busyness["wednesday"]["22"] = 1
    if not has_opening_hours:
        club.hours = None
    known_clubs.get_club.side_effect = None
    known_clubs.get_club.return_value = club

    entry = await _setup_club_only_entry(hass, ["CLUB-A"])
    entity_id = _entity_id(
        hass, "sensor", f"{entry.entry_id}_club_CLUB-A_quietest_hour_today"
    )
    assert hass.states.get(entity_id).state == expected


async def test_options_flow_removes_and_adds_clubs(
    hass: HomeAssistant,
    enable_custom_integrations: None,
    known_clubs: AsyncMock,
) -> None:
    """Clearing a club removes its device; a search adds another."""
    entry = await _setup_club_only_entry(hass, ["CLUB-A"])
    assert _club_device(hass, entry.entry_id, "CLUB-A")

    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["step_id"] == "init"
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {CONF_CLUBS: [], CONF_SEARCH: "Amsterdam"}
    )
    assert result["step_id"] == "add_clubs"
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {CONF_CLUBS: ["CLUB-B"]}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()

    assert entry.options[CONF_CLUBS] == ["CLUB-B"]
    assert _club_device(hass, entry.entry_id, "CLUB-A") is None
    assert (
        _entity_id(hass, "sensor", f"{entry.entry_id}_club_CLUB-A_expected_busyness")
        is None
    )
    assert _club_device(hass, entry.entry_id, "CLUB-B")
    assert _entity_id(hass, "sensor", f"{entry.entry_id}_club_CLUB-B_expected_busyness")


async def test_adding_a_club_keeps_the_other_clubs_available(
    hass: HomeAssistant,
    enable_custom_integrations: None,
    known_clubs: AsyncMock,
) -> None:
    """A change of clubs does not reload the entry, so no entity blinks."""
    entry = await _setup_club_only_entry(hass, ["CLUB-A"])
    utrecht_id = _entity_id(
        hass, "sensor", f"{entry.entry_id}_club_CLUB-A_expected_busyness"
    )
    utrecht_states: list[str] = []

    def record_utrecht_state(event) -> None:
        if event.data["entity_id"] == utrecht_id and event.data["new_state"]:
            utrecht_states.append(event.data["new_state"].state)

    hass.bus.async_listen("state_changed", record_utrecht_state)
    hass.config_entries.async_update_entry(
        entry, options={CONF_CLUBS: ["CLUB-A", "CLUB-B"]}
    )
    await hass.async_block_till_done()

    assert "unavailable" not in utrecht_states
    amsterdam_id = _entity_id(
        hass, "sensor", f"{entry.entry_id}_club_CLUB-B_expected_busyness"
    )
    assert hass.states.get(amsterdam_id) is not None

    # Following a club again after dropping it adds its entities back.
    hass.config_entries.async_update_entry(entry, options={CONF_CLUBS: ["CLUB-A"]})
    await hass.async_block_till_done()
    assert hass.states.get(amsterdam_id) is None
    hass.config_entries.async_update_entry(
        entry, options={CONF_CLUBS: ["CLUB-A", "CLUB-B"]}
    )
    await hass.async_block_till_done()
    assert hass.states.get(amsterdam_id) is not None
    assert "unavailable" not in utrecht_states


async def test_account_entry_follows_home_club(
    hass: HomeAssistant,
    enable_custom_integrations: None,
    known_clubs: AsyncMock,
) -> None:
    """Without a clubs option, the member's home club id is resolved and stored."""
    known_clubs.resolve_club.side_effect = lambda reference: CLUBS_BY_ID.get(reference)
    account_client = AsyncMock()
    account_client.get_member.return_value = SimpleNamespace(
        membership_type="Test",
        home_club="Some name",
        home_club_id="CLUB-A",
        member_since=None,
        has_debt=False,
    )
    account_client.get_all_visits.return_value = []
    account_client.get_body_measurements.return_value = []
    account_client.get_badges.return_value = []
    account_client.get_streak.return_value = None

    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="test-member",
        data={CONF_REFRESH_TOKEN: "test-refresh-token"},
    )
    entry.add_to_hass(hass)
    with patch(
        "custom_components.basic_fit.BasicFitClient.create",
        return_value=account_client,
    ):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

    known_clubs.resolve_club.assert_awaited_once_with("CLUB-A")
    assert entry.options[CONF_CLUBS] == ["CLUB-A"]
    assert _entity_id(hass, "sensor", f"{entry.entry_id}_club_CLUB-A_expected_busyness")
    assert _entity_id(hass, "sensor", f"{entry.entry_id}_visits_total")


async def test_account_entry_without_matching_home_club(
    hass: HomeAssistant,
    enable_custom_integrations: None,
    setup_integration,
    content_client: AsyncMock,
) -> None:
    """An unresolved home club leaves the option unset and setup succeeds."""
    entry = await setup_integration([])

    assert content_client.resolve_club.await_count >= 1
    assert CONF_CLUBS not in entry.options
    assert entry.state is config_entries.ConfigEntryState.LOADED


async def test_diagnostics_and_health_for_club_only_entry(
    hass: HomeAssistant,
    enable_custom_integrations: None,
    known_clubs: AsyncMock,
) -> None:
    """Diagnostics and system health work for an entry without tokens."""
    entry = await _setup_club_only_entry(hass, ["CLUB-A"])

    diagnostics = await async_get_config_entry_diagnostics(hass, entry)
    assert diagnostics["entry"]["club_only"] is True
    assert "coordinator" not in diagnostics
    assert diagnostics["club_coordinator"]["clubs"]["CLUB-A"]["has_busyness_profile"]

    health = await async_check_api_health(hass)
    assert health["status"] == "ok"
    assert health["healthy_entries"] == 1
