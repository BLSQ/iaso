from django.conf import settings


def get_server_url() -> str:
    """URL of this Iaso server.

    For tasks running on the worker `settings.SSL_ON` isn't reliable so we hardcode https by default
    and make an exception for localhost.
    """
    domain = settings.DNS_DOMAIN
    scheme = "http" if domain.startswith("localhost") else "https"
    return f"{scheme}://{domain}"
