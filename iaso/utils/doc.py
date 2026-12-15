from collections.abc import Callable
from typing import Any, TypeVar


T = TypeVar("T")


def format_doc(**kwargs: Any) -> Callable[[T], T]:
    """Interpolate placeholders into a class or function docstring."""

    def decorator(obj: T) -> T:
        if obj.__doc__:
            obj.__doc__ = obj.__doc__.format(**kwargs)
        return obj

    return decorator
