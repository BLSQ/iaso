from django.db import migrations


ENKETO = "ENKETO"


def add_enketo_flag_to_existing_accounts(apps, schema_editor):
    """Existing accounts keep Enketo; remove the flag from an account to switch it to ODK web-forms"""
    AccountFeatureFlag = apps.get_model("iaso", "AccountFeatureFlag")
    Account = apps.get_model("iaso", "Account")
    flag, _ = AccountFeatureFlag.objects.get_or_create(
        code=ENKETO, defaults={"name": "Use Enketo instead of ODK web-forms to fill forms on the web"}
    )
    for account in Account.objects.all():
        account.feature_flags.add(flag)


def remove_enketo_flag(apps, schema_editor):
    apps.get_model("iaso", "AccountFeatureFlag").objects.filter(code=ENKETO).delete()


class Migration(migrations.Migration):
    dependencies = [
        ("iaso", "0427_backfill_importgpkg_account"),
    ]

    operations = [
        migrations.RunPython(add_enketo_flag_to_existing_accounts, remove_enketo_flag, elidable=True),
    ]
