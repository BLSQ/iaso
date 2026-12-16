"""Keep this empty migration so that the migration graph stays the same on the trypelim databases that applied it.

It used to create trypelim-specific indexes on `iaso_instance`. The trypelim plugin now creates them with its
`create_trypelim_indexes` command, so that iaso itself doesn't get a unique constraint on the instance uuids.
"""

from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [
        ("iaso", "0344_merge_20250922_1243"),
    ]

    operations = []
