from django.utils.http import url_has_allowed_host_and_scheme
from rest_framework import serializers

from iaso.models import Account


DEFAULT_NEXT = "/"


def safe_next_path(next_path: str) -> str:
    """`next_path` when it is a path of this site, `DEFAULT_NEXT` otherwise (never another host)."""
    if (
        next_path
        and next_path.startswith("/")
        and not next_path.startswith("//")
        and "\\" not in next_path
        and url_has_allowed_host_and_scheme(next_path, allowed_hosts=None)
    ):
        return next_path
    return DEFAULT_NEXT


class AccountSwitchSerializer(serializers.Serializer):
    account_id = serializers.PrimaryKeyRelatedField(queryset=Account.objects.none(), write_only=True, required=True)
    next = serializers.CharField(
        required=False,
        allow_blank=True,
        write_only=True,
        help_text="Path to open in the new account. Anything but a path of this site is replaced by /.",
    )

    def __init__(self, *args, **kwargs):
        account_id_qs = kwargs.pop("account_id_qs", None)
        super().__init__(*args, **kwargs)
        if getattr(self.context.get("request", None), "user", None):
            self.fields["account_id"].queryset = (
                account_id_qs if account_id_qs else Account.objects.filter_for_user(self.context["request"].user)
            )

    def validate_next(self, value):
        return safe_next_path(value)


class AccountSwitchResponseSerializer(serializers.Serializer):
    next = serializers.CharField(read_only=True, help_text="Path for the frontend to open in the new account.")
