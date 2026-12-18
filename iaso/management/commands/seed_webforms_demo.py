"""Local demo data to try ODK web-forms (instead of Enketo) in its 3 modes. See ENKETO-TO-WEBFORMS.md.

    docker compose exec iaso python manage.py seed_webforms_demo

Idempotent: everything is looked up by name, existing demo submissions are recreated.
"""

import hashlib
import struct
import zlib

from io import BytesIO
from uuid import uuid4

from django.conf import settings
from django.contrib.auth.models import User
from django.core.files.base import ContentFile
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone
from openpyxl import Workbook

from iaso import periods
from iaso.models import (
    Account,
    AccountFeatureFlag,
    DataSource,
    Form,
    FormAttachment,
    FormVersion,
    Instance,
    InstanceFile,
    OrgUnit,
    OrgUnitType,
    Profile,
    Project,
    SourceVersion,
)
from iaso.modules import MODULES
from iaso.odk import parsing
from iaso.webforms.session import WEBFORMS_FEATURE_FLAG


ACCOUNT_NAME = "Belgium web-forms demo"
USERNAME = PASSWORD = "webforms_demo"
VISIT_FORM_ID = "belgium_hf_visit"
FEEDBACK_FORM_ID = "belgium_public_feedback"
VISIT_VERSION = "2026120801"
FEEDBACK_VERSION = "2026120802"
REFERRAL_FORM_ID = "belgium_patient_referral"
REFERRAL_VERSION = "2026120803"
HEALTH_CENTRE_REF = "BE-BRU-HC1"
VILLAGES_CSV = b"name,label\nixelles,Ixelles\nuccle,Uccle\nschaerbeek,Schaerbeek\n"


def solid_png(width=240, height=160, rgb=(46, 125, 50)) -> bytes:
    """A plain coloured png, visible in the image question without shipping a binary fixture"""

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    row = b"\x00" + bytes(rgb) * width
    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", zlib.compress(row * height))
        + chunk(b"IEND", b"")
    )


VISIT_SURVEY = [
    ("type", "name", "label", "required", "constraint", "calculation", "appearance"),
    # injectables: filled by Iaso from the org unit (a constant calculation is dropped so the value stays)
    ("calculate", "current_ou_name", "", "", "", "''", ""),
    ("calculate", "current_ou_type_name", "", "", "", "''", ""),
    ("calculate", "parent1_ou_name", "", "", "", "''", ""),
    (
        "note",
        "intro",
        "Visit of **${current_ou_name}** (${current_ou_type_name}) in ${parent1_ou_name}",
        "",
        "",
        "",
        "",
    ),
    ("text", "visitor_name", "Visitor name", "yes", "", "", ""),
    ("integer", "staff_count", "Number of staff present", "yes", ". >= 0", "", ""),
    ("select_one yes_no", "running_water", "Running water?", "yes", "", "", ""),
    (
        "select_one_from_file villages.csv",
        "village",
        "Main village served (choices from a csv attachment)",
        "",
        "",
        "",
        "",
    ),
    ("image", "photo", "Photo of the facility", "", "", "", ""),
    ("geopoint", "location", "Location", "", "", "", ""),
    ("begin_repeat", "services", "Services", "", "", "", ""),
    ("text", "service_name", "Service name", "", "", "", ""),
    ("end_repeat", "", "", "", "", "", ""),
    ("text", "comment", "Comment", "", "", "", "multiline"),
]
FEEDBACK_SURVEY = [
    ("type", "name", "label", "required", "constraint", "calculation", "appearance"),
    ("calculate", "current_ou_name", "", "", "", "''", ""),
    ("note", "intro", "Your feedback about ${current_ou_name}", "", "", "", ""),
    ("select_one satisfaction", "satisfaction", "How satisfied are you?", "yes", "", "", ""),
    ("text", "feedback", "Anything to add?", "", "", "", "multiline"),
]
HEALTH_FACILITY_TYPE = "Health facility (web-forms demo)"
# web-forms can't answer these in a browser: the page adds a scan button and an org unit picker
REFERRAL_SURVEY = [
    ("type", "name", "label", "required", "intent", "appearance"),
    ("barcode", "patient_card", "Patient card (scan its QR code)", "yes", "", ""),
    ("text", "reason", "Reason of the referral", "yes", "", "multiline"),
    (
        "begin_group",
        "referred_to",
        "Referred to",
        "",
        f"ex:org.bluesquare.iaso.action.pick_ou(map='id:ou_id;name:ou_name;path:ou_path',ou_type='{HEALTH_FACILITY_TYPE}')",
        "field-list",
    ),
    ("text", "ou_name", "Health facility", "yes", "", ""),
    ("text", "ou_id", "Health facility id", "", "", ""),
    ("text", "ou_path", "Location", "", "", ""),
    ("end_group", "", "", "", "", ""),
]
CHOICES = [
    ("list_name", "name", "label"),
    ("yes_no", "yes", "Yes"),
    ("yes_no", "no", "No"),
    ("satisfaction", "good", "Good"),
    ("satisfaction", "average", "Average"),
    ("satisfaction", "bad", "Bad"),
]


def xlsform(survey_rows, form_id, title, version) -> bytes:
    workbook = Workbook()
    survey_sheet = workbook.active
    survey_sheet.title = "survey"
    for row in survey_rows:
        survey_sheet.append(row)
    choices_sheet = workbook.create_sheet("choices")
    for row in CHOICES:
        choices_sheet.append(row)
    settings_sheet = workbook.create_sheet("settings")
    settings_sheet.append(("form_id", "form_title", "version"))
    settings_sheet.append((form_id, title, version))
    content = BytesIO()
    workbook.save(content)
    return content.getvalue()


class Command(BaseCommand):
    help = "Seed an account, forms, org units and submissions to try ODK web-forms instead of Enketo"

    def handle(self, *args, **options):
        if not settings.DEBUG:
            raise CommandError("Cannot use this command in non-debug mode")

        account, _ = Account.objects.get_or_create(name=ACCOUNT_NAME)
        account.modules = [module.codename for module in MODULES]
        webforms_flag = AccountFeatureFlag.objects.get(code=WEBFORMS_FEATURE_FLAG)  # created by a migration
        account.feature_flags.add(webforms_flag)  # the point of the demo: web-forms
        source, _ = DataSource.objects.get_or_create(name=f"{ACCOUNT_NAME} pyramid")
        version, _ = SourceVersion.objects.get_or_create(data_source=source, number=1)
        account.default_version = version
        account.save()

        project, _ = Project.objects.get_or_create(
            name=ACCOUNT_NAME, account=account, defaults={"app_id": "be.webforms.demo"}
        )
        source.projects.add(project)

        org_unit_types = {}
        for depth, (type_name, short_name) in enumerate(
            [("Country", "CTRY"), ("Region", "REG"), ("Health facility", "HF")], start=1
        ):
            org_unit_type, _ = OrgUnitType.objects.get_or_create(
                name=f"{type_name} (web-forms demo)", defaults={"short_name": short_name, "depth": depth}
            )
            org_unit_type.projects.add(project)
            org_unit_types[type_name] = org_unit_type

        belgium = self.org_unit("Belgium", "BE", org_unit_types["Country"], version, parent=None)
        brussels = self.org_unit("Brussels", "BE-BRU", org_unit_types["Region"], version, parent=belgium)
        health_centre = self.org_unit(
            "Ixelles health centre", HEALTH_CENTRE_REF, org_unit_types["Health facility"], version, parent=brussels
        )
        for name, source_ref, parent in [
            ("Saint-Gilles health centre", "BE-BRU-HC2", brussels),
            (
                "Berchem health centre",
                "BE-ANT-HC1",
                self.org_unit("Antwerp", "BE-ANT", org_unit_types["Region"], version, parent=belgium),
            ),
        ]:
            self.org_unit(name, source_ref, org_unit_types["Health facility"], version, parent=parent)
        source.default_version = version
        source.save()

        user = self.demo_user(account, project)

        visit_form = self.form(
            project,
            "Belgium health facility visit",
            VISIT_FORM_ID,
            VISIT_VERSION,
            VISIT_SURVEY,
            single_per_period=True,
            org_unit_type=org_unit_types["Health facility"],
        )
        attachment_content = ContentFile(VILLAGES_CSV, name="villages.csv")
        FormAttachment.objects.update_or_create(
            form=visit_form,
            name="villages.csv",
            defaults={"file": attachment_content, "md5": hashlib.md5(VILLAGES_CSV).hexdigest()},
        )
        feedback_form = self.form(
            project,
            "Belgium public feedback",
            FEEDBACK_FORM_ID,
            FEEDBACK_VERSION,
            FEEDBACK_SURVEY,
            single_per_period=False,
            org_unit_type=org_unit_types["Health facility"],
        )

        referral_form = self.form(
            project,
            "Belgium patient referral",
            REFERRAL_FORM_ID,
            REFERRAL_VERSION,
            REFERRAL_SURVEY,
            single_per_period=False,
            org_unit_type=org_unit_types["Health facility"],
        )

        demo_instances = Instance.objects.filter(form__in=[visit_form, feedback_form, referral_form])
        InstanceFile.objects.filter(instance__in=demo_instances).delete()
        demo_instances.delete()
        existing = self.visit_submission(visit_form, project, health_centre, user, period="2026Q3")

        self.print_links(project, visit_form, feedback_form, referral_form, health_centre, existing)

    def org_unit(self, name, source_ref, org_unit_type, version, parent):
        org_unit, _ = OrgUnit.objects.update_or_create(
            source_ref=source_ref,
            version=version,
            defaults={
                "name": name,
                "org_unit_type": org_unit_type,
                "parent": parent,
                "validation_status": OrgUnit.VALIDATION_VALID,
            },
        )
        return org_unit

    def demo_user(self, account, project):
        user, _ = User.objects.get_or_create(username=USERNAME)
        user.set_password(PASSWORD)
        # superuser: no permission set to maintain for a demo; data is still scoped by the profile's account
        user.is_superuser = user.is_staff = True
        user.save()
        profile, _ = Profile.objects.update_or_create(user=user, defaults={"account": account})
        profile.projects.set([project])
        return user

    def form(self, project, name, form_id, version_id, survey_rows, single_per_period, org_unit_type):
        form = Form.objects.filter(form_id=form_id, projects=project).first() or Form.objects.create(
            name=name, form_id=form_id
        )
        form.name = name
        form.single_per_period = single_per_period
        form.period_type = periods.PERIOD_TYPE_QUARTER
        form.periods_before_allowed = 4
        form.periods_after_allowed = 1
        form.save()
        form.projects.add(project)
        form.org_unit_types.add(org_unit_type)
        if not form.form_versions.filter(version_id=version_id).exists():
            xls = xlsform(survey_rows, form_id, name, version_id)
            xls_buffer = BytesIO(xls)
            xls_buffer.name = f"{form_id}.xlsx"
            survey = parsing.parse_xls_form(xls_buffer)
            FormVersion.objects.create_for_form_and_survey(
                form=form, survey=survey, xls_file=ContentFile(xls, name=f"{form_id}.xlsx")
            )
        return form

    def visit_submission(self, form, project, org_unit, user, period):
        uuid = str(uuid4())
        xml = (
            f'<data xmlns:jr="http://openrosa.org/javarosa" xmlns:orx="http://openrosa.org/xforms" '
            f'id="{VISIT_FORM_ID}" version="{VISIT_VERSION}">'
            f"<current_ou_name>{org_unit.name}</current_ou_name>"
            f"<current_ou_type_name>{org_unit.org_unit_type.name}</current_ou_type_name>"
            f"<parent1_ou_name>{org_unit.parent.name}</parent1_ou_name>"
            "<intro/><visitor_name>Marie Dupont</visitor_name><staff_count>4</staff_count>"
            "<running_water>yes</running_water><village>ixelles</village><photo>facility.png</photo>"
            "<location>50.8333 4.3667 0 10</location>"
            "<services><service_name>Vaccination</service_name></services>"
            "<services><service_name>Antenatal care</service_name></services>"
            "<comment>Seeded submission, edit me</comment>"
            f"<meta><instanceID>uuid:{uuid}</instanceID></meta></data>"
        ).encode()
        now = timezone.now()
        instance = Instance.objects.create(
            form=form,
            name=form.name,
            uuid=uuid,
            file=ContentFile(xml, name=f"{uuid}.xml"),
            file_name=f"{uuid}.xml",
            org_unit=org_unit,
            period=period,
            project=project,
            created_by=user,
            last_modified_by=user,
            source_created_at=now,
            source_updated_at=now,
        )
        instance.get_and_save_json_of_xml()
        InstanceFile.objects.create(
            instance=instance, name="facility.png", file=ContentFile(solid_png(), name="facility.png")
        )
        return instance

    def print_links(self, project, visit_form, feedback_form, referral_form, health_centre, existing):
        base = "http://localhost:8081"
        public = (
            f"{base}/api/enketo/public_create_url/?token={project.external_token}"
            f"&form_id={VISIT_FORM_ID}&external_org_unit_id={HEALTH_CENTRE_REF}"
        )
        self.stdout.write(
            f"""
Account "{ACCOUNT_NAME}" ({WEBFORMS_FEATURE_FLAG} flag => ODK web-forms)
Login: {base}/login/  user / password: {USERNAME} / {PASSWORD}

1. Authenticated (dashboard)
   create: {base}/dashboard/forms/submissions/list/formIds/{visit_form.id}/tab/list/isSearchActive/true  -> "Create" button, org unit "{health_centre.name}", period 2026Q4
   edit:   {base}/dashboard/forms/submission/instanceId/{existing.id}  -> edit action (pencil)

2. Invoice app (external DHIS2 user, returns JSON with the url to open)
   edit the 2026Q3 submission: {public}&period=2026Q3&external_user_id=dhis2-demo-user
   create for 2026Q4:          {public}&period=2026Q4&external_user_id=dhis2-demo-user
   with DHIS2 export on save:  add &to_export=true (needs a DHIS2 mapping, expect an export error otherwise)

3. Anonymous
   public link (redirects):    {base}/api/fill/{feedback_form.uuid}/{health_centre.id}/2026Q4
   public_create_url, no user: {base}/api/enketo/public_create_url/?token={project.external_token}&form_id={FEEDBACK_FORM_ID}&external_org_unit_id={HEALTH_CENTRE_REF}&period=2026Q4

4. QR code scan + org unit picker (intent), what the mobile app does
   {base}/api/fill/{referral_form.uuid}/{health_centre.id}/2026Q4

Compare with Enketo: remove the {WEBFORMS_FEATURE_FLAG} flag from the account (Django admin > Accounts) and reopen the same links.
Internal testing: without the flag, a user given the "Forms and submissions - ODK web-forms" permission (directly or
through a user role) still gets web-forms from the dashboard; public links follow the account flag only.
"""
        )
