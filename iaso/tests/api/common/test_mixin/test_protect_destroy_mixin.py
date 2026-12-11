from django.db.models import ProtectedError
from django.test import SimpleTestCase
from rest_framework.exceptions import MethodNotAllowed
from rest_framework.test import APIRequestFactory

from iaso.api.common.mixin import ProtectDestroyMixin


class Household:
    def __init__(self, *protected_objects):
        self.protected_objects = protected_objects

    def delete(self):
        raise ProtectedError("protected", set(self.protected_objects))


class Entity:
    pass


class MissionEntityType:
    pass


class HouseholdViewSet(ProtectDestroyMixin):
    request = APIRequestFactory().delete("/households/1/")


class ProtectDestroyMixinTestCase(SimpleTestCase):
    def assertDeletionRefused(self, instance, expected_detail):
        with self.assertRaises(MethodNotAllowed) as refused:
            HouseholdViewSet().perform_destroy(instance)
        self.assertEqual(str(refused.exception.detail), expected_detail)

    def test_names_the_linked_model(self):
        self.assertDeletionRefused(
            Household(Entity(), Entity()), "Cannot delete Household as it is linked to one or more Entitys"
        )

    def test_names_every_linked_model_in_a_stable_order(self):
        """`protected_objects` is a set: its iteration order must not change the message."""
        expected = "Cannot delete Household as it is linked to one or more Entitys, MissionEntityTypes"
        for protected_objects in [(Entity(), MissionEntityType()), (MissionEntityType(), Entity(), Entity())]:
            with self.subTest([o.__class__.__name__ for o in protected_objects]):
                self.assertDeletionRefused(Household(*protected_objects), expected)
