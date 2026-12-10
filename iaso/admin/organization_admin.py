from django.contrib import admin

from iaso.models import Account, Organization


class AccountInline(admin.TabularInline):
    model = Account
    fields = ("name", "default_version", "created_at")
    readonly_fields = fields
    extra = 0
    can_delete = False
    show_change_link = True

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(Organization)
class OrganizationAdmin(admin.ModelAdmin):
    list_display = ("name", "created_at", "updated_at")
    search_fields = ("name", "id")
    inlines = [AccountInline]
