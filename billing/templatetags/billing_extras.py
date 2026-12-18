from django import template
from django.templatetags.static import static

from billing.gst import fmt_rate

register = template.Library()


@register.filter
def inr(value):
    """1234567.5 -> '12,34,567.50' (Indian digit grouping)."""
    try:
        number = float(value)
    except Exception:
        return value
    negative = number < 0
    number = abs(number)
    integer = int(number)
    fraction = f"{number - integer:.2f}"[1:]

    digits = str(integer)
    if len(digits) > 3:
        last3 = digits[-3:]
        rest = digits[:-3]
        parts = []
        while len(rest) > 2:
            parts.insert(0, rest[-2:])
            rest = rest[:-2]
        if rest:
            parts.insert(0, rest)
        digits = ",".join(parts) + "," + last3

    return ("-" if negative else "") + digits + fraction


@register.filter
def money(value):
    """Alias of `inr` kept for convenience."""
    return inr(value)


@register.filter
def rate_fmt(value):
    return fmt_rate(value or 0)


@register.simple_tag
def icon(path):
    return static(path)
