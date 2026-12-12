import re
import zoneinfo
from functools import lru_cache

from django.core.exceptions import ValidationError

HEX_COLOR = re.compile(r'^#[0-9a-fA-F]{6}$')
ORG_SLUG = re.compile(r'^[a-z0-9](?:[a-z0-9-]{0,38}[a-z0-9])?$')
CURRENCY = re.compile(r'^[A-Z]{3}$')
RESERVED_SLUGS = {'www', 'admin', 'api', 'app', 'static', 'media', 'mail', 'support', 'drp', 'platform', 'login'}


def validate_hex_color(value):
    if not HEX_COLOR.match(value or ''):
        raise ValidationError('Enter a colour as #RRGGBB.')


def validate_org_slug(value):
    if not ORG_SLUG.match(value or '') or value in RESERVED_SLUGS:
        raise ValidationError('Use lowercase letters, numbers and hyphens only (not a reserved word).')


def validate_currency_code(value):
    if not CURRENCY.match(value or ''):
        raise ValidationError('Enter a 3-letter currency code such as USD.')


@lru_cache(maxsize=1)
def _timezones():
    return zoneinfo.available_timezones()


def validate_timezone_name(value):
    if value not in _timezones():
        raise ValidationError('Unknown timezone.')
