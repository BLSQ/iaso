from django.contrib import admin

from iaso.models import BlacklistedAccessToken


@admin.register(BlacklistedAccessToken)
class BlacklistedAccessTokenAdmin(admin.ModelAdmin):
    fields = ("jti", "user_id", "created_at", "updated_at")
    readonly_fields = ("created_at", "updated_at")
    list_display = ("jti", "user_id", "created_at", "updated_at")
    search_fields = ("jti", "user_id")
    ordering = ("-created_at",)
