"""Small template helpers for the page layout (icons, menu, status chips).

Load them in a template with {% load ui %}.
"""
import re
from functools import lru_cache

from django import template
from django.contrib.staticfiles import finders
from django.utils.html import format_html
from django.utils.safestring import mark_safe

register = template.Library()


@lru_cache(maxsize=None)
def _svg(name):
    """Read static/icons/<name>.svg once and keep it in memory."""
    if not re.fullmatch(r'[a-z0-9-]+', name):
        return ''
    path = finders.find(f'icons/{name}.svg')
    if not path:
        return ''
    with open(path, encoding='utf-8') as f:
        svg = f.read()
    svg = re.sub(r'<!--.*?-->', '', svg, flags=re.S).strip()
    # Our own class and aria-hidden: icons are decoration, the text next to
    # them says what they mean.
    svg = re.sub(r'\sclass="[^"]*"', '', svg)
    return svg.replace('<svg', '<svg class="icon" aria-hidden="true" focusable="false"', 1)


@register.simple_tag
def icon(name):
    """{% icon "search" %} draws a Lucide icon from static/icons/."""
    return mark_safe(_svg(name))


@register.simple_tag(takes_context=True)
def nav_current(context, *prefixes, exclude=''):
    """'page' when the current address starts with one of the prefixes
    (and not with one of the comma-separated `exclude` prefixes).

    Used as aria-current="{% nav_current '/sales/' %}" so the menu shows
    which section you are in.
    """
    request = context.get('request')
    path = request.path if request else ''
    if any(path.startswith(e) for e in exclude.split(',') if e):
        return 'false'
    for prefix in prefixes:
        if (prefix == '/' and path == '/') or (prefix != '/' and path.startswith(prefix)):
            return 'page'
    return 'false'


# Which colour each status gets. The text is always shown too, so colour is
# never the only signal.
TONES = {
    'paid': 'success', 'received': 'success', 'approved': 'success', 'active': 'success',
    'partial': 'warning', 'pending': 'warning', 'waiting for approval': 'warning',
    'due': 'danger', 'rejected': 'danger',
    'in transit': 'transit',
    'reversed': 'void', 'cancelled': 'void', 'inactive': 'neutral',
}
TONE_ICONS = {
    'success': 'circle-check', 'warning': 'clock', 'danger': 'circle-alert',
    'transit': 'truck', 'void': 'ban', 'neutral': '', 'info': '',
}


@register.simple_tag
def chip(label, tone=''):
    """{% chip "Paid" %} draws a coloured status label with an icon."""
    label = str(label)
    tone = tone or TONES.get(label.lower(), 'info')
    icon_name = TONE_ICONS.get(tone, '')
    return format_html('<span class="chip chip-{}">{}{}</span>', tone,
                       mark_safe(_svg(icon_name)) if icon_name else '', label)


@register.filter
def money(value):
    """12345.5 -> '12,345.50' (thousands separated, always 2 decimals)."""
    try:
        return f'{value:,.2f}'
    except (TypeError, ValueError):
        return value


@register.filter
def pay_status(sale):
    """Paid / Partial / Due for an invoice (needs sale.total and sale.due)."""
    if getattr(sale, 'due', 0) <= 0:
        return 'Paid'
    return 'Partial' if sale.due < sale.total else 'Due'
