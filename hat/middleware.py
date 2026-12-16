from threading import local


_thread_locals = local()


def get_current_request():
    """
    :returns the HttpRequest object for this thread
    """
    return getattr(_thread_locals, "request", None)


def get_current_user():
    """
    :returns the current user if it exists or None otherwise
    """
    request = get_current_request()
    if request:
        return getattr(request, "user", None)
    return None


# For usage in tests
def set_current_user(user=None):
    request = get_current_request()
    if request:
        request.user = user


class ThreadLocalMiddleware:
    """
    Middleware to add the HttpRequest to thread local storage
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        _thread_locals.request = request
        try:
            return self.get_response(request)
        finally:
            # Don't leak the request (and its user) to whatever runs next in this thread
            _thread_locals.request = None
