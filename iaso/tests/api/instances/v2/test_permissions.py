from django.contrib.auth.models import User
from rest_framework import status

from hat.api_import.models import APIImport
from iaso.tests.api.instances.v2.fixtures import URL, InstancesV2TestCase, requires_odk_cli


@requires_odk_cli
class InstancesV2PermissionsTestCase(InstancesV2TestCase):
    def test_a_superuser_without_profile_is_refused(self):
        """Every permission, but no account: nothing to read or to write in."""
        instance = self.create()
        imports = APIImport.objects.count()
        self.client.force_authenticate(User.objects.create_superuser("belgium_root"))

        responses = {
            "GET": self.client.get(f"{URL}{instance.id}/"),
            "PATCH": self.client.patch(f"{URL}{instance.id}/", {"period": "202612"}, format="json"),
            "POST": self.post(self.payload()),
        }

        for method, response in responses.items():
            with self.subTest(method=method):
                self.assertJSONResponse(response, status.HTTP_403_FORBIDDEN)
        instance.refresh_from_db()
        self.assertEqual(instance.period, "202611")
        self.assertEqual(APIImport.objects.count(), imports)
