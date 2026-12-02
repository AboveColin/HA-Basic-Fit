"""Constants for the Basic-Fit integration."""

DOMAIN = "basic_fit"

# Config entry keys
CONF_REFRESH_TOKEN = "refresh_token"
CONF_ACCESS_TOKEN = "access_token"
CONF_ACCESS_EXPIRES_AT = "access_expires_at"
CONF_CLIENT_ID = "client_id"
CONF_REDIRECT_URI = "redirect_uri"
CONF_OBTAINED_AT = "obtained_at"
CONF_MEMBER_NAME = "member_name"
# Basic-Fit's own stable member identifier. Used as the config-entry
# unique_id; a member's display name can be changed, membership_number cannot.
CONF_MEMBER_ID = "member_id"

# Config flow keys
CONF_REDIRECT = "redirect"

# Manufacturer string used for the Home Assistant device registry entry.
MANUFACTURER = "Basic-Fit"

# A club-only entry follows clubs without a Basic-Fit account. Its data holds
# CONF_ENTRY_TYPE = ENTRY_TYPE_CLUBS; account entries do not set the key.
CONF_ENTRY_TYPE = "entry_type"
ENTRY_TYPE_CLUBS = "clubs"
CLUB_ONLY_UNIQUE_ID = "club_busyness"

# Options key holding the followed clubs as a list of Basic-Fit club ids.
CONF_CLUBS = "clubs"
CONF_SEARCH = "search"
DEFAULT_CLUB_ONLY_TITLE = "Basic-Fit clubs"
