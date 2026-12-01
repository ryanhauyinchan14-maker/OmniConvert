"""OmniConvert package metadata."""

APP_NAME = "OmniConvert"
APP_VERSION = "1.1.0"
APP_AUTHOR = "Ryan Chan"
APP_TAGLINE = "100% Local · Ad-Free · Unlimited File Size Universal Converter"

try:
    from ._build_info import APP_BUILD_ID, APP_RELEASE_NOTES
except Exception:
    APP_BUILD_ID = "dev"
    APP_RELEASE_NOTES = ""
