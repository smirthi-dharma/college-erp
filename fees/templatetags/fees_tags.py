from django import template

from fees.models import rupees as _rupees

register = template.Library()


@register.filter
def rupees(paise):
    """Paise to 'Rs 1,23,456.50' style digits (without the Rs)."""
    return _rupees(paise)
