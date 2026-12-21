from django import forms
from django.contrib import admin

from iaso.admin import IasoJSONEditorWidget
from iaso.models import OpenHEXAInstance, OpenHEXAWorkspace


class OpenHEXAInstanceAdminForm(forms.ModelForm):
    class Meta:
        model = OpenHEXAInstance
        fields = ("name", "url", "token", "description")
        widgets = {
            "token": forms.PasswordInput(render_value=True),
        }


class OpenHEXAWorkspaceAdminForm(forms.ModelForm):
    class Meta:
        model = OpenHEXAWorkspace
        fields = (
            "openhexa_instance",
            "account",
            "slug",
            "description",
            "config",
        )
        widgets = {
            "config": IasoJSONEditorWidget,
        }


class OpenHEXAWorkspaceInline(admin.TabularInline):
    model = OpenHEXAWorkspace
    extra = 1
    fields = (
        "account",
        "slug",
        "description",
    )


@admin.register(OpenHEXAInstance)
class OpenHEXAInstanceAdmin(admin.ModelAdmin):
    form = OpenHEXAInstanceAdminForm
    list_display = ("name", "url", "created_at", "updated_at")
    search_fields = ("name", "url")
    list_filter = ("created_at", "updated_at")
    inlines = [OpenHEXAWorkspaceInline]


@admin.register(OpenHEXAWorkspace)
class OpenHEXAWorkspaceAdmin(admin.ModelAdmin):
    form = OpenHEXAWorkspaceAdminForm
    list_display = (
        "account",
        "organization",
        "openhexa_instance",
        "slug",
        "created_at",
        "updated_at",
    )
    search_fields = (
        "slug",
        "description",
    )
    list_filter = (
        "openhexa_instance",
        "account",
        "organization",
        "created_at",
        "updated_at",
    )
    list_select_related = ("account", "organization", "openhexa_instance")
    # Filled from the account on save
    readonly_fields = ("organization",)
