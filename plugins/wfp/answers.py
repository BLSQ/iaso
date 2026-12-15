"""Reading the answers of the WFP submissions: first filled field, numbers of the text answers."""


def first_of(data, *keys):
    """Return the first non-None, non-empty value for the given *keys*."""
    for key in keys:
        val = data.get(key)
        if val is not None and val != "":
            return val
    return None


def safe_int(val, default=0):
    try:
        return int(val)
    except (ValueError, TypeError):
        return default


def safe_float(val, default=None):
    try:
        return float(val)
    except (ValueError, TypeError):
        return default
