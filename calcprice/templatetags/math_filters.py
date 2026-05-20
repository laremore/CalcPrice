from django import template

register = template.Library()

@register.filter
def multiply(value, arg):
  
    try:
        return float(value) * float(arg)
    except (ValueError, TypeError):
        return 0

@register.filter
def add(value, arg):
   
    try:
        return float(value) + float(arg)
    except (ValueError, TypeError):
        return value

@register.filter
def status_filter(queryset, status):
  
    return queryset.filter(status=status)