"""Config flow for the Basic-Fit integration."""

from __future__ import annotations

import logging
from typing import Any

import voluptuous as vol
from basicfit import (
    AuthManager,
    BasicFitClient,
    Club,
    PkceChallenge,
    parse_redirect,
    start_login,
)
from basicfit.exceptions import BasicFitError, BasicFitValidationError
from homeassistant import config_entries
from homeassistant.core import HomeAssistant, callback
from homeassistant.data_entry_flow import FlowResult
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
)

from .clubs import async_search_clubs, club_label, followed_club_ids, is_club_only_entry
from .const import (
    CLUB_ONLY_UNIQUE_ID,
    CONF_ACCESS_EXPIRES_AT,
    CONF_ACCESS_TOKEN,
    CONF_CLIENT_ID,
    CONF_CLUBS,
    CONF_ENTRY_TYPE,
    CONF_MEMBER_ID,
    CONF_MEMBER_NAME,
    CONF_OBTAINED_AT,
    CONF_REDIRECT,
    CONF_REDIRECT_URI,
    CONF_REFRESH_TOKEN,
    CONF_SEARCH,
    DEFAULT_CLUB_ONLY_TITLE,
    DOMAIN,
    ENTRY_TYPE_CLUBS,
)

_LOGGER = logging.getLogger(__name__)


class CannotConnect(HomeAssistantError):
    """The Basic-Fit service could not be reached."""


class InvalidAuth(HomeAssistantError):
    """The pasted redirect / code was invalid."""


class NoClubsFound(HomeAssistantError):
    """A club search returned no clubs."""


SEARCH_SCHEMA = vol.Schema({vol.Required(CONF_SEARCH): str})


def club_picker(clubs: dict[str, str]) -> SelectSelector:
    """Return a multi-select of clubs, given club id to label."""
    return SelectSelector(
        SelectSelectorConfig(
            options=[
                SelectOptionDict(value=club_id, label=label)
                for club_id, label in clubs.items()
            ],
            multiple=True,
            mode=SelectSelectorMode.LIST,
        )
    )


async def async_find_clubs(hass: HomeAssistant, search: str) -> dict[str, Club]:
    """Return the clubs matching a search, keyed by club id."""
    try:
        clubs = await async_search_clubs(hass, search.strip())
    except BasicFitError as err:
        raise CannotConnect(str(err)) from err
    if not clubs:
        raise NoClubsFound(search)
    return {club.club_id: club for club in clubs}


class ConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Set up a Basic-Fit account (browser PKCE login) or club busyness only."""

    VERSION = 1

    def __init__(self) -> None:
        self._challenge: PkceChallenge | None = None
        self._entry: config_entries.ConfigEntry | None = None
        self._found_clubs: dict[str, Club] = {}

    @staticmethod
    @callback
    def async_get_options_flow(
        config_entry: config_entries.ConfigEntry,
    ) -> config_entries.OptionsFlow:
        """Return the flow that changes the followed clubs."""
        return ClubOptionsFlow()

    def _new_challenge(self) -> PkceChallenge:
        self._challenge = start_login()
        return self._challenge

    async def _exchange_and_validate(self, redirect: str) -> tuple[dict, str]:
        """Exchange the pasted redirect for tokens and read the member name."""
        assert self._challenge is not None
        try:
            code = parse_redirect(redirect, expected_state=self._challenge.state)
        except BasicFitValidationError as err:
            raise InvalidAuth(str(err)) from err

        session = async_get_clientsession(self.hass)
        try:
            tokens = await AuthManager.async_exchange_code(
                session, code, self._challenge.verifier
            )
        except BasicFitError as err:
            raise InvalidAuth(str(err)) from err

        client = BasicFitClient.create(tokens, session=session)
        try:
            member = await client.get_member()
        except BasicFitError as err:
            raise CannotConnect(str(err)) from err

        data = {
            CONF_REFRESH_TOKEN: tokens.refresh_token,
            CONF_ACCESS_TOKEN: tokens.access_token,
            CONF_ACCESS_EXPIRES_AT: tokens.access_expires_at,
            CONF_CLIENT_ID: tokens.client_id,
            CONF_REDIRECT_URI: tokens.redirect_uri,
            CONF_OBTAINED_AT: tokens.obtained_at,
            CONF_MEMBER_NAME: member.name,
            CONF_MEMBER_ID: member.membership_number,
        }
        return data, member.name or "Basic-Fit"

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        """Ask whether to connect an account or only follow clubs."""
        return self.async_show_menu(step_id="user", menu_options=["account", "clubs"])

    async def async_step_account(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        """Present the login URL and collect the pasted redirect."""
        if any(
            not is_club_only_entry(entry) for entry in self._async_current_entries()
        ):
            return self.async_abort(reason="already_configured")

        errors: dict[str, str] = {}
        if user_input is not None:
            try:
                data, title = await self._exchange_and_validate(
                    user_input[CONF_REDIRECT]
                )
                await self.async_set_unique_id(str(data.get(CONF_MEMBER_ID) or title))
                self._abort_if_unique_id_configured()
                return self.async_create_entry(title=f"Basic-Fit ({title})", data=data)
            except InvalidAuth:
                errors["base"] = "invalid_auth"
            except CannotConnect:
                errors["base"] = "cannot_connect"
            except Exception:  # pylint: disable=broad-except
                _LOGGER.exception("Unexpected Basic-Fit login failure")
                errors["base"] = "unknown"

        challenge = self._new_challenge()
        return self.async_show_form(
            step_id="account",
            data_schema=vol.Schema({vol.Required(CONF_REDIRECT): str}),
            errors=errors,
            description_placeholders={"authorize_url": challenge.authorize_url},
        )

    async def async_step_clubs(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        """Search for clubs to follow without a Basic-Fit account."""
        await self.async_set_unique_id(CLUB_ONLY_UNIQUE_ID)
        self._abort_if_unique_id_configured(error="clubs_already_configured")

        errors: dict[str, str] = {}
        if user_input is not None:
            try:
                self._found_clubs = await async_find_clubs(
                    self.hass, user_input[CONF_SEARCH]
                )
            except CannotConnect:
                errors["base"] = "club_search_failed"
            except NoClubsFound:
                errors["base"] = "no_clubs_found"
            else:
                return await self.async_step_clubs_select()

        return self.async_show_form(
            step_id="clubs", data_schema=SEARCH_SCHEMA, errors=errors
        )

    async def async_step_clubs_select(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        """Pick the clubs to follow from the search results."""
        errors: dict[str, str] = {}
        if user_input is not None:
            selected = user_input.get(CONF_CLUBS) or []
            if selected:
                first_club = self._found_clubs.get(selected[0])
                return self.async_create_entry(
                    title=(first_club.name if first_club else None)
                    or DEFAULT_CLUB_ONLY_TITLE,
                    data={CONF_ENTRY_TYPE: ENTRY_TYPE_CLUBS},
                    options={CONF_CLUBS: selected},
                )
            errors["base"] = "no_club_selected"

        labels = {
            club_id: club_label(club) for club_id, club in self._found_clubs.items()
        }
        return self.async_show_form(
            step_id="clubs_select",
            data_schema=vol.Schema({vol.Required(CONF_CLUBS): club_picker(labels)}),
            errors=errors,
        )

    async def async_step_reauth(self, entry_data: dict[str, Any]) -> FlowResult:
        """Start re-authentication for an existing entry."""
        entry_id = self.context.get("entry_id")
        self._entry = (
            self.hass.config_entries.async_get_entry(entry_id) if entry_id else None
        )
        if self._entry is None:
            return self.async_abort(reason="unknown_entry")
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        """Collect a fresh browser login and update the existing entry."""
        errors: dict[str, str] = {}
        if user_input is not None and self._entry is not None:
            try:
                data, _ = await self._exchange_and_validate(user_input[CONF_REDIRECT])
                await self.async_set_unique_id(str(data.get(CONF_MEMBER_ID)))
                self._abort_if_unique_id_mismatch(reason="wrong_account")
                return self.async_update_reload_and_abort(
                    self._entry, data={**self._entry.data, **data}
                )
            except InvalidAuth:
                errors["base"] = "invalid_auth"
            except CannotConnect:
                errors["base"] = "cannot_connect"
            except Exception:  # pylint: disable=broad-except
                _LOGGER.exception("Unexpected Basic-Fit re-authentication failure")
                errors["base"] = "unknown"

        challenge = self._new_challenge()
        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=vol.Schema({vol.Required(CONF_REDIRECT): str}),
            errors=errors,
            description_placeholders={"authorize_url": challenge.authorize_url},
        )


class ClubOptionsFlow(config_entries.OptionsFlow):
    """Change the clubs an entry follows: keep, remove, or search to add."""

    def __init__(self) -> None:
        self._kept_club_ids: list[str] = []
        self._found_clubs: dict[str, Club] = {}

    def _followed_club_labels(self) -> dict[str, str]:
        """Return followed club ids with a label, from the loaded club data."""
        domain_data = self.hass.data.get(DOMAIN, {}).get(self.config_entry.entry_id)
        club_coordinator = (domain_data or {}).get("club_coordinator")
        loaded_clubs = (club_coordinator.data if club_coordinator else None) or {}
        return {
            club_id: club_label(loaded_clubs[club_id])
            if club_id in loaded_clubs
            else club_id
            for club_id in followed_club_ids(self.config_entry)
        }

    def _save(self, club_ids: list[str]) -> FlowResult:
        return self.async_create_entry(
            data={
                **self.config_entry.options,
                CONF_CLUBS: list(dict.fromkeys(club_ids)),
            }
        )

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        """Show the followed clubs and an optional search for more."""
        followed_labels = self._followed_club_labels()
        errors: dict[str, str] = {}
        if user_input is not None:
            self._kept_club_ids = list(user_input.get(CONF_CLUBS) or [])
            search = (user_input.get(CONF_SEARCH) or "").strip()
            if not search:
                return self._save(self._kept_club_ids)
            try:
                self._found_clubs = await async_find_clubs(self.hass, search)
            except CannotConnect:
                errors["base"] = "club_search_failed"
            except NoClubsFound:
                errors["base"] = "no_clubs_found"
            else:
                return await self.async_step_add_clubs()

        schema: dict[Any, Any] = {}
        if followed_labels:
            # A suggested value, not a default: clearing every club must
            # submit nothing rather than fall back to the followed clubs.
            schema[
                vol.Optional(
                    CONF_CLUBS, description={"suggested_value": list(followed_labels)}
                )
            ] = club_picker(followed_labels)
        schema[vol.Optional(CONF_SEARCH)] = str
        return self.async_show_form(
            step_id="init", data_schema=vol.Schema(schema), errors=errors
        )

    async def async_step_add_clubs(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        """Pick clubs from the search results to add to the followed clubs."""
        if user_input is not None:
            return self._save(
                self._kept_club_ids + list(user_input.get(CONF_CLUBS) or [])
            )

        labels = {
            club_id: club_label(club) for club_id, club in self._found_clubs.items()
        }
        already_followed = [
            club_id for club_id in self._kept_club_ids if club_id in labels
        ]
        return self.async_show_form(
            step_id="add_clubs",
            data_schema=vol.Schema(
                {
                    vol.Optional(
                        CONF_CLUBS, description={"suggested_value": already_followed}
                    ): club_picker(labels)
                }
            ),
        )
