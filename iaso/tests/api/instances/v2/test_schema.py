from iaso.api.instances.v2.schema import ERROR_CODES
from iaso.test import APITestCase, SwaggerTestCaseMixin


COLLECTION = "/api/v2/instances/"
DETAIL = "/api/v2/instances/{id}/"

#: per operation: its responses, its parameters (name: type), its examples, whether it takes files
OPERATIONS = {
    (COLLECTION, "post"): {
        "responses": {"200", "201", "400", "401", "403"},
        "parameters": {"dry_run": "boolean"},
        "examples": 6,
        "multipart": True,
    },
    (DETAIL, "get"): {
        "responses": {"200", "401", "403", "404"},
        "parameters": {"id": "integer"},
        "examples": 1,
        "multipart": False,
    },
    (DETAIL, "patch"): {
        "responses": {"200", "400", "401", "403", "404"},
        "parameters": {"id": "integer", "dry_run": "boolean"},
        "examples": 6,
        "multipart": True,
    },
}


class InstancesV2SchemaTestCase(SwaggerTestCaseMixin, APITestCase):
    """The OpenAPI documentation of `/api/v2/instances/`: what a client generator and the Swagger UI read."""

    @classmethod
    def setUpTestData(cls):
        account = cls.create_account_datasource_version_project("Belgium source", "Belgium", "Belgium health")[0]
        cls.user = cls.create_user_with_profile(username="belgium_reader", account=account)

    def setUp(self):
        super().setUp()
        self.client.force_authenticate(self.user)

    def operation(self, path: str, method: str) -> dict:
        return self.get_openapi_schema()["paths"][path][method]

    def test_every_example_matches_its_schema(self):
        for (path, method), expected in OPERATIONS.items():
            operation = self.operation(path, method)
            bodies = [("request", operation.get("requestBody", {}).get("content", {}).get("application/json", {}))]
            bodies += [
                (code, response.get("content", {}).get("application/json", {}))
                for code, response in operation["responses"].items()
            ]
            checked = []
            for where, body in bodies:
                for name, example in body.get("examples", {}).items():
                    component = body["schema"]["$ref"].rsplit("/", 1)[-1]
                    with self.subTest(path=path, method=method, where=where, example=name):
                        self.assertResponseCompliantToSwagger(example["value"], component)
                    checked.append(f"{where} {name}")
            self.assertEqual(len(checked), expected["examples"], f"{method} {path}, examples checked: {checked}")

    def test_responses_documented(self):
        for (path, method), expected in OPERATIONS.items():
            operation = self.operation(path, method)
            with self.subTest(path=path, method=method):
                self.assertEqual(set(operation["responses"]), expected["responses"])
                media_types = {
                    media for response in operation["responses"].values() for media in response.get("content", {})
                }
                self.assertLessEqual(media_types, {"application/json"}, "JSON only: no CSV renderer")

    def test_parameters(self):
        for (path, method), expected in OPERATIONS.items():
            parameters = self.operation(path, method)["parameters"]
            with self.subTest(path=path, method=method):
                self.assertEqual({p["name"]: p["schema"]["type"] for p in parameters}, expected["parameters"])

    def test_multipart_bodies_take_files(self):
        for (path, method), expected in OPERATIONS.items():
            if not expected["multipart"]:
                continue
            schema = self.operation(path, method)["requestBody"]["content"]["multipart/form-data"]["schema"]
            with self.subTest(path=path, method=method):
                self.assertEqual(schema["required"], ["payload"])
                self.assertEqual(schema["additionalProperties"]["format"], "binary")

    def test_error_codes_enumerated(self):
        schemas = self.get_openapi_schema()["components"]["schemas"]
        code = schemas["InstanceV2Error"]["properties"]["code"]
        enum_name = code["allOf"][0]["$ref"].rsplit("/", 1)[-1]
        self.assertEqual(schemas[enum_name]["enum"], list(ERROR_CODES))
        for name, meaning in ERROR_CODES.items():
            self.assertIn(f"- `{name}`: {meaning}", code["description"])
