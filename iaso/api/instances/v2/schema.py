"""The OpenAPI documentation of `/api/v2/instances/`: parameters, multipart bodies and examples. The examples are
checked against the schema by the tests (`test_schema.py`)."""

from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiExample, OpenApiParameter


#: `code` of a problem, and what it means
ERROR_CODES = {
    "INVALID": "Not a valid value (type, format, a ref or uuid used twice in the request...)",
    "UNKNOWN_REFERENCE": "No such form, project, org unit, form version or entity type for this user",
    "UNKNOWN_QUESTION": "No question of this name in the form version",
    "AMBIGUOUS_QUESTION": "Several questions of the form version have this name, in different groups: none can be answered",
    "NOT_A_QUESTION": "A name of the form that takes no answer (a group, a note)",
    "READ_ONLY": "A read-only question can't be answered",
    "UNKNOWN_CHOICE": "Not a choice of this select question",
    "NOT_RELEVANT": "An answer to a question not relevant with the other answers",
    "REQUIRED": "A required question isn't answered",
    "CONSTRAINT": "The answer breaks the question's constraint (`message` is the form's constraint message)",
    "CALCULATION_MISMATCH": "A computed value sent differs from what the form computes",
    "CALCULATION_IGNORED": "Warning: a computed value that depends on the time (`now()`...) was sent, the server's is kept",
    "MISSING_ATTACHMENT": "A binary answer names a file not sent in the request",
    "CONFLICT": "Already taken (uuid, single-per-period slot, file name) or changed since `expected_updated_at`",
    "UUID_NOT_AVAILABLE": "The uuid is taken by an instance this user can't see",
    "DROPPED": "Warning: moved to another form version, the answer to a question it doesn't have is dropped",
    "INVALID_SUBMISSION": "The stored XML of the instance is missing, can't be read, or isn't one of its form",
    "NOT_CHECKED": "odk_cli couldn't check the instance (busy, or failing on this form): send it again later",
}
ERROR_CODE_CHOICES = [(code, code) for code in ERROR_CODES]

DRY_RUN_PARAMETER = OpenApiParameter(
    name="dry_run",
    type=OpenApiTypes.BOOL,
    location=OpenApiParameter.QUERY,
    description="Check everything (odk_cli included) without saving anything",
)

FILE_PARTS = {
    "type": "string",
    "format": "binary",
    "description": "One part per file, named as the binary answer gives it (`front.jpg`), or `<ref>/<name>` "
    "when several instances of the request have a file of that name",
}


def multipart_schema(payload_description: str) -> dict:
    return {
        "type": "object",
        "properties": {"payload": {"type": "string", "description": payload_description}},
        "required": ["payload"],
        "additionalProperties": FILE_PARTS,
    }


CREATE_MULTIPART = multipart_schema('The JSON body as text: {"instances": [...]}')
PATCH_MULTIPART = multipart_schema('The JSON body as text: {"content": {...}, ...}')

UUID = "6f1c4a1e-0d3b-4b8e-9d1a-2a9f0c6b1e01"

CREATE_EXAMPLES = [
    OpenApiExample(
        "Create",
        request_only=True,
        media_type="application/json",
        value={
            "instances": [
                {
                    "ref": "row-12",
                    "uuid": UUID,
                    "form_id": 12,
                    "org_unit_id": 123,
                    "period": "202611",
                    "source_created_at": "2026-11-08T09:30:00Z",
                    "location": {"latitude": 50.85, "longitude": 4.35, "altitude": 30, "accuracy": 5},
                    "content": {
                        "head_name": "Alice",
                        "population": "7",
                        "child": [{"child_name": "Bob", "child_age": "4"}],
                    },
                }
            ]
        },
    ),
    OpenApiExample(
        "Register an entity",
        description="With the entity type's reference form: registers a new entity (uuid generated if absent)",
        request_only=True,
        media_type="application/json",
        value={
            "instances": [
                {
                    "form_id": 14,
                    "org_unit_id": 123,
                    "entity": {"entity_type_id": 4},
                    "content": {"first_name": "Alice", "birth_date": "2020-05-01"},
                }
            ]
        },
    ),
    OpenApiExample(
        "Created",
        response_only=True,
        status_codes=["201"],
        value={
            "results": [{"ref": "row-12", "status": "created", "id": 456, "uuid": UUID, "form_version": "2026110801"}],
            "import_id": 9812,
        },
    ),
    OpenApiExample(
        "Valid (dry_run)",
        response_only=True,
        status_codes=["200"],
        value={
            "results": [{"ref": "row-12", "status": "valid", "uuid": UUID, "form_version": "2026110801"}],
            "import_id": 9811,
        },
    ),
    OpenApiExample(
        "Refused instance",
        description="Every instance's problems; `field` points into what was sent",
        response_only=True,
        status_codes=["400"],
        value={
            "results": [
                {
                    "ref": "row-12",
                    "status": "refused",
                    "errors": [
                        {
                            "code": "CONSTRAINT",
                            "field": "content.child[1].child_age",
                            "question": "child/child_age",
                            "message": "Under 5 only",
                            "answer": "7",
                        },
                        {
                            "code": "REQUIRED",
                            "field": "content.head_name",
                            "question": "household/head_name",
                            "message": "Answer is required",
                        },
                    ],
                },
                {"ref": "row-13", "status": "valid", "uuid": UUID, "form_version": "2026110801"},
            ],
            "import_id": 9813,
        },
    ),
    OpenApiExample(
        "Refused request",
        description="The body itself is refused: not a list of instances, more than 100, a file no answer names...",
        response_only=True,
        status_codes=["400"],
        value={
            "errors": [
                {"code": "INVALID", "field": "instances", "message": "Ensure this field has at least 1 elements."}
            ],
            "import_id": 9814,
        },
    ),
]

INSTANCE_EXAMPLE = {
    "id": 456,
    "uuid": UUID,
    "form_id": 12,
    "project_id": 3,
    "org_unit_id": 123,
    "period": "202611",
    "source_created_at": "2026-11-08T09:30:00Z",
    "location": {"latitude": 50.85, "longitude": 4.35, "altitude": 30.0, "accuracy": "5.00"},
    "updated_at": "2026-11-08T10:00:00.123456Z",
    "deleted": False,
    "content": {
        "head_name": "Alice",
        "population": "7",
        "double_population": "14",
        "child": [{"child_name": "Bob", "child_age": "4"}],
        "_version": "2026110801",
        "instanceID": f"uuid:{UUID}",
    },
    "hidden_fields": [],
}

RETRIEVE_EXAMPLES = [OpenApiExample("Instance", response_only=True, status_codes=["200"], value=INSTANCE_EXAMPLE)]

PATCH_EXAMPLES = [
    OpenApiExample(
        "Change answers",
        description="`null` clears an answer; in a repeat, `{}` leaves an instance as it is, a longer list adds some",
        request_only=True,
        media_type="application/json",
        value={
            "content": {"population": "8", "child": [{}, {"child_name": "Eve"}]},
            "expected_updated_at": "2026-11-08T10:00:00.123456Z",
        },
    ),
    OpenApiExample(
        "Remove a repeat instance",
        description="The first child removed: the second one becomes the first",
        request_only=True,
        media_type="application/json",
        value={"content": {"child": [None, {"child_age": "3"}]}},
    ),
    OpenApiExample(
        "Move to another form version",
        description="The answers of questions that version doesn't have are dropped (`DROPPED` warnings)",
        request_only=True,
        media_type="application/json",
        value={"content": {"_version": "2026120101", "phone": "+32 2 123 45 67"}},
    ),
    OpenApiExample(
        "Change the org unit and period",
        request_only=True,
        media_type="application/json",
        value={"org_unit_id": 124, "period": "202612"},
    ),
    OpenApiExample(
        "Saved",
        response_only=True,
        status_codes=["200"],
        value={
            "instance": {**INSTANCE_EXAMPLE, "content": {**INSTANCE_EXAMPLE["content"], "population": "8"}},
            "warnings": [
                {
                    "code": "CONSTRAINT",
                    "field": "content.child[1].child_age",
                    "question": "child/child_age",
                    "message": "Already in the instance, left as it is: Under 5 only",
                    "answer": "7",
                }
            ],
            "import_id": 9815,
        },
    ),
    OpenApiExample(
        "Refused",
        response_only=True,
        status_codes=["400"],
        value={
            "errors": [
                {
                    "code": "CONFLICT",
                    "field": "expected_updated_at",
                    "message": "The instance changed since: read it again",
                }
            ],
            "import_id": 9816,
        },
    ),
]
