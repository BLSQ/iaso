from django.contrib.auth.models import Permission
from django.test import RequestFactory

from iaso.api.bulk_create_users.serializers import BulkCreateItemSerializer, assignable_org_units
from iaso.models import Account, OrgUnit, OrgUnitType, Project, Team, UserRole
from iaso.test import PasswordValidationTestMixin, TestCase


class TestBulkCreateItemSerializer(TestCase):
    def setUp(self):
        account = Account.objects.create(name="account")
        self.user = self.create_user_with_profile(username="test", account=account)
        request = RequestFactory()
        request.user = self.user
        self.context = {"request": request}

    def test_valid_phone_number(self):
        phone_number = "+12345678912"
        expected_output = "+12345678912"
        serializer = BulkCreateItemSerializer(data={"phone_number": phone_number}, context=self.context)

        self.assertFalse(serializer.is_valid(raise_exception=False))
        self.assertNotIn("phone_number", serializer.errors)

        self.assertEqual(serializer.validate_phone_number(phone_number), expected_output)

    def test_invalid_phone_number(self):
        invalid_phone_number = "+12345"

        serializer = BulkCreateItemSerializer(data={"phone_number": invalid_phone_number}, context=self.context)

        self.assertFalse(serializer.is_valid(raise_exception=False))

        self.assertIn("phone_number", serializer.errors)

        self.assertEqual(serializer.errors["phone_number"][0].code, "invalid")
        self.assertEqual(serializer.errors["phone_number"][0], "Invalid phone number: +12345")

    def test_number_parse_exception(self):
        phone_number = "This is not a phone number"

        serializer = BulkCreateItemSerializer(data={"phone_number": phone_number}, context=self.context)

        self.assertFalse(serializer.is_valid(raise_exception=False))

        self.assertIn("phone_number", serializer.errors)

        self.assertEqual(serializer.errors["phone_number"][0].code, "invalid")
        self.assertEqual(
            serializer.errors["phone_number"][0], "Invalid phone number format: This is not a phone number"
        )

    def test_qs_cache_querysets_are_used_without_being_evaluated(self):
        # Evaluating the org unit querysets loads the whole pyramid of the account in memory (IA-5823)
        qs_cache = {
            "permissions": Permission.objects.all(),
            "user_roles": UserRole.objects.all(),
            "teams": Team.objects.all(),
            "editable_org_unit_types": OrgUnitType.objects.all(),
            "projects": Project.objects.all(),
            "orgunit": OrgUnit.objects.all(),
            "orgunit__source_ref": OrgUnit.objects.all(),
        }

        with self.assertNumQueries(0):
            serializer = BulkCreateItemSerializer(data={}, context=self.context, qs_cache=qs_cache)

        for field_name, queryset in qs_cache.items():
            self.assertIs(serializer.fields[field_name].child_relation.queryset, queryset, field_name)


class AssignableOrgUnitsTestCase(TestCase):
    def test_only_id_and_name_are_loaded(self):
        account, _source, version, _project = self.create_account_datasource_version_project(
            "source", "Belgium", "project"
        )
        account.default_version = version
        account.save()
        belgium = OrgUnit.objects.create(name="Belgium", version=version)
        user = self.create_user_with_profile(username="admin", account=account)

        sql = str(assignable_org_units(user).query)

        self.assertEqual(sql.split(" FROM ")[0], 'SELECT "iaso_orgunit"."id", "iaso_orgunit"."name"')
        self.assertQuerySetEqual(assignable_org_units(user), [belgium])


class BulkCreateItemSerializerPasswordValidationTestCase(TestCase, PasswordValidationTestMixin):
    def setUp(self):
        self.account, self.data_source, self.source_version, self.project = (
            self.create_account_datasource_version_project(
                account_name="account", project_name="project", source_name="source"
            )
        )
        self.account.enforce_password_validation = True
        self.account.save()

        self.password = "secret_password1234"
        self.user = self.create_user_with_profile(
            username="username",
            account=self.account,
            first_name="first_name",
            last_name="last_name",
            email="valid@email.com",
        )
        self.user.set_password(self.password)
        self.user.save()

        request = RequestFactory()
        request.user = self.user
        self.context = {"request": request}

    def test_happy_path(self):
        data = {
            "username": "new_user",
            "password": "a-complex-456789123-pass####word-with-lots-of-$$$stuff",
            "email": "valid@email.com",
            "first_name": "first_name",
            "last_name": "last_name",
        }
        serializer = BulkCreateItemSerializer(data=data, context=self.context)
        self.assertTrue(serializer.is_valid())

    def test_password_validation_too_short_too_common(self):
        data = {
            "username": "new_user",
            "password": "a",
            "email": "valid@email.com",
            "first_name": "first_name",
            "last_name": "last_name",
        }
        serializer = BulkCreateItemSerializer(data=data, context=self.context)
        self.assertFalse(serializer.is_valid(raise_exception=False))
        self.assertIn("password", serializer.errors)
        errors = serializer.errors["password"]
        self.assertIn(self.ERROR_PASSWORD_TOO_SHORT, errors)
        self.assertIn(self.ERROR_PASSWORD_TOO_COMMON, errors)

    def test_password_validation_too_similar_username(self):
        data = {
            "username": "new_user",
            "password": "new_user2",
            "email": "valid@email.com",
            "first_name": "first_name",
            "last_name": "last_name",
        }
        serializer = BulkCreateItemSerializer(data=data, context=self.context)
        self.assertFalse(serializer.is_valid(raise_exception=False))
        self.assertIn("password", serializer.errors)
        errors = serializer.errors["password"]
        self.assertIn(self.ERROR_PASSWORD_TOO_SIMILAR_USERNAME, errors)

    def test_password_validation_too_similar_email(self):
        data = {
            "username": "new_user",
            "password": "valid@email.com4",
            "email": "valid@email.com",
            "first_name": "first_name",
            "last_name": "last_name",
        }
        serializer = BulkCreateItemSerializer(data=data, context=self.context)
        self.assertFalse(serializer.is_valid(raise_exception=False))
        self.assertIn("password", serializer.errors)
        errors = serializer.errors["password"]
        self.assertIn(self.ERROR_PASSWORD_TOO_SIMILAR_EMAIL, errors)

    def test_password_validation_too_similar_first_name(self):
        data = {
            "username": "new_user",
            "password": "first_name420",
            "email": "valid@email.com",
            "first_name": "first_name",
            "last_name": "last_name",
        }
        serializer = BulkCreateItemSerializer(data=data, context=self.context)
        self.assertFalse(serializer.is_valid(raise_exception=False))
        self.assertIn("password", serializer.errors)
        errors = serializer.errors["password"]
        self.assertIn(self.ERROR_PASSWORD_TOO_SIMILAR_FIRST_NAME, errors)

    def test_password_validation_too_similar_last_name(self):
        data = {
            "username": "new_user",
            "password": "last_name420",
            "email": "valid@email.com",
            "first_name": "long first and complex name",
            "last_name": "last_name",
        }
        serializer = BulkCreateItemSerializer(data=data, context=self.context)
        self.assertFalse(serializer.is_valid(raise_exception=False))
        self.assertIn("password", serializer.errors)
        errors = serializer.errors["password"]
        self.assertIn(self.ERROR_PASSWORD_TOO_SIMILAR_LAST_NAME, errors)

    def test_password_validation_not_only_numeric(self):
        data = {
            "username": "new_user",
            "password": "0123456789876543210",
            "email": "valid@email.com",
            "first_name": "long first and complex name",
            "last_name": "last_name",
        }
        serializer = BulkCreateItemSerializer(data=data, context=self.context)
        self.assertFalse(serializer.is_valid(raise_exception=False))
        self.assertIn("password", serializer.errors)
        errors = serializer.errors["password"]
        self.assertIn(self.ERROR_PASSWORD_NUMERIC, errors)
