from django import template
from datetime import datetime

register = template.Library()

@register.filter
def add(value, arg):
 
    try:
        return float(value) + float(arg)
    except (ValueError, TypeError):
        return value

@register.filter
def filter_active(rates, today_str):

    try:
        today = datetime.strptime(today_str, "%Y-%m-%d").date()
        active_rates = []
        for rate in rates:
            if 'rate_validity2' in rate and rate['rate_validity2']:
                if rate['rate_validity2'] >= today:
                    active_rates.append(rate)
            elif 'actual_date' in rate and rate['actual_date']:
                if rate['actual_date'] <= today:
                    active_rates.append(rate)
        return active_rates
    except:
        return rates

@register.filter
def get_item(dictionary, key):
 
    return dictionary.get(key)