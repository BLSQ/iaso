import django.db.models.deletion

from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("iaso", "0432_move_orphans_to_unassigned_organization"),
    ]

    operations = [
        migrations.AlterField(
            model_name="account",
            name="organization",
            field=models.ForeignKey(
                blank=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="accounts",
                to="iaso.organization",
            ),
        ),
    ]
