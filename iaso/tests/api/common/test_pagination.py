from django.test import SimpleTestCase
from rest_framework import serializers
from rest_framework.request import Request
from rest_framework.test import APIRequestFactory

from iaso.api.common import Paginator, WithCountPaginatorMixin


class WithCountPaginator(WithCountPaginatorMixin, Paginator):
    pass


class WithCountPaginatorMixinTestCase(SimpleTestCase):
    def get_with_count(self, query_params):
        request = Request(APIRequestFactory().get("/", query_params))
        return WithCountPaginator().get_with_count(request)

    def test_counts_by_default(self):
        self.assertTrue(self.get_with_count({}))

    def test_empty_value_is_the_default(self):
        self.assertTrue(self.get_with_count({"with_count": ""}))

    def test_parses_booleans(self):
        for value, expected in [("true", True), ("True", True), ("1", True), ("false", False), ("0", False)]:
            with self.subTest(value=value):
                self.assertEqual(self.get_with_count({"with_count": value}), expected)

    def test_invalid_value_is_a_validation_error(self):
        with self.assertRaises(serializers.ValidationError) as context:
            self.get_with_count({"with_count": "maybe"})

        self.assertEqual(context.exception.detail, {"with_count": ["Must be a valid boolean."]})

    def test_documents_the_param(self):
        parameters = WithCountPaginator().get_schema_operation_parameters(view=None)

        with_count = next(parameter for parameter in parameters if parameter["name"] == "with_count")
        self.assertEqual(with_count["schema"], {"type": "boolean", "default": True})
        self.assertIn("`count` and `pages` are then null", with_count["description"])
