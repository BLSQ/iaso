import django.db.models.deletion

from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("iaso", "0433_account_organization_required"),
    ]

    operations = [
        migrations.AlterField(
            model_name="datasource",
            name="organization",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.PROTECT,
                related_name="data_sources",
                to="iaso.organization",
            ),
        ),
        migrations.AlterField(
            model_name="orgunittype",
            name="organization",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.PROTECT,
                related_name="org_unit_types",
                to="iaso.organization",
            ),
        ),
    ]
