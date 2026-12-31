from django.db import migrations


def sync_needs_authentication_with_require_authentication_flag(apps, schema_editor):
    """Mobile auth checks `needs_authentication`. Align it with the REQUIRE_AUTHENTICATION flag."""
    Project = apps.get_model("iaso", "Project")
    ProjectFeatureFlags = apps.get_model("iaso", "ProjectFeatureFlags")
    project_ids = ProjectFeatureFlags.objects.filter(featureflag__code="REQUIRE_AUTHENTICATION").values_list(
        "project_id", flat=True
    )
    Project.objects.filter(id__in=project_ids, needs_authentication=False).update(needs_authentication=True)


class Migration(migrations.Migration):
    dependencies = [
        ("iaso", "0431_backfill_metric_types_and_openhexa_workspaces_organization"),
    ]

    operations = [
        migrations.RunPython(
            sync_needs_authentication_with_require_authentication_flag,
            migrations.RunPython.noop,
        ),
    ]
