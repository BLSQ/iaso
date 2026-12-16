from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("wfp", "0035_alter_wfppermissionsupport_options_and_more"),
    ]

    operations = [
        migrations.AlterField(
            model_name="journey",
            name="exit_type",
            field=models.CharField(
                blank=True,
                choices=[
                    ("death", "Death"),
                    ("cured", "Cured"),
                    ("dismissed_due_to_cheating", "Dismissal"),
                    ("voluntary_withdrawal", "Voluntary Withdrawal"),
                    ("transfer_to_otp", "Transfer To OTP"),
                    ("transfer_from_other_otp", "Transfer in from other OTP"),
                    ("transfer_to_tsfp", "Transfer To TSFP"),
                    ("transfer_from_other_tsfp", "Transfer in from other TSFP"),
                    ("transfer_to_bsfp", "Transfer To BSFP"),
                    ("non_respondent", "Non respondent"),
                    ("transferred_out", "Transferred out"),
                    ("defaulter", "Defaulter"),
                    ("age_limit", "Age limit reached"),
                    ("exited_child_death", "Exited child death"),
                    ("other", "Other"),
                ],
                db_index=True,
                max_length=50,
                null=True,
            ),
        ),
    ]
