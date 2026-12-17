class NoIndexMiddleware:
    """Keep every IASO host out of search results.

    robots.txt must allow the crawl, otherwise Bing keeps a URL it already knows.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        response["X-Robots-Tag"] = "noindex, nofollow"
        return response
