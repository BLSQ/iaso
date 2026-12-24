# Write instances with the API v2

`/api/v2/instances/` creates and changes instances (form submissions) from their answers as JSON, without writing their XML. The XML is
built and checked by [odk_cli](https://github.com/BLSQ/odk-cli), the engine of ODK Collect: the form's calculations,
relevance, required questions and constraints apply as on a phone.

Get a token as in [Use the APIs](use_iaso_apis.md); the user needs the "Edit submissions" permission (reading needs
"Submissions").

## The content

`content` has the shape of an instance's `json` (as `GET /api/instances/{id}/` or `GET /api/v2/instances/{id}/`
return it):

- the answers by question name, groups left out, as text like the instance holds them:
  `{"head_name": "Alice", "population": "7"}`; a number (`7`) is also accepted and stored as text;
- a repeat group as a list, one object per repeat: `"child": [{"child_name": "Bob"}, {"child_name": "Eve"}]`;
- a "select multiple" as the instance holds it, its choices in one space-separated text: `"fever cough"`; a list
  (`["fever", "cough"]`) is also accepted and joined with spaces;
- a question name used in several groups can't be answered: refused (`AMBIGUOUS_QUESTION`), as `content` has one value
  per name; rename the questions in the form;
- `_version`: the form version (the latest one if absent); any version of the form can be used.

Values the form computes (calculations, `start`, `deviceid`...) are computed by the server. They can be sent back as
read: a calculation sent is compared with the computed one and the instance refused if they differ
(`CALCULATION_MISMATCH`); values that depend on the time (`now()`, `today()`, `start`...) are only reported in
`warnings`. The org unit's values (`current_ou_name`, `parent1_ou_id`...) are filled from `org_unit_id`.

## Create

```bash
curl -X POST "$IASO/api/v2/instances/" \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{
    "instances": [
      {
        "ref": "row-12",
        "uuid": "6f1c4a1e-0d3b-4b8e-9d1a-2a9f0c6b1e01",
        "form_id": 12,
        "org_unit_id": 123,
        "period": "202611",
        "content": {"head_name": "Alice", "population": "7", "child": [{"child_name": "Bob", "child_age": "4"}]}
      }
    ]
  }'
```

```json
{
  "results": [
    {"ref": "row-12", "status": "created", "id": 456, "uuid": "6f1c4a1e-…", "form_version": "2026110801"}
  ],
  "import_id": 9812
}
```

- 1 to 100 instances per request, **all or none**: if one is refused, nothing is saved.
- `uuid`: sending the same instance again (a retry after a timeout) answers `"status": "unchanged"`, with its
  `entity_uuid` if any. Anything different with the same uuid - an answer more or less, another org unit, period,
  location... - is refused (`CONFLICT`, use `PATCH`), as is the uuid of a deleted instance. Generated when absent.
- `ref`: your own key (a row number), repeated in the results, unique in the request. Defaults to the position in
  the list.
- Optional: `project_id` (required when the form is in several projects), `source_created_at`, `location`
  (`latitude`, `longitude`, `altitude`, `accuracy`), `entity` (below).
- A form taking one instance per period ("single per period"): a second one for the same org unit and period
  is refused (`CONFLICT` on `period`), change the first one with `PATCH`. A `PATCH` can't move an instance into a
  taken slot either.
- `?dry_run=true`: checks everything, saves nothing.
- `import_id`: every request is kept, refused or not, in the API imports.

### Refused

`400`, nothing saved. The problems of every instance in `results`, `field` pointing into what was sent:

```json
{
  "results": [
    {
      "ref": "row-12",
      "status": "refused",
      "errors": [
        {"code": "CONSTRAINT", "field": "content.child[1].child_age", "question": "child/child_age",
         "message": "Under 5 only", "answer": "7"},
        {"code": "REQUIRED", "field": "content.head_name", "question": "household/head_name",
         "message": "Answer is required"}
      ]
    }
  ],
  "import_id": 9813
}
```

A request refused as a whole (not a list of 1 to 100 instances, an unknown field, a file no answer names...) answers
`{"errors": [...]}` instead, the same problems as an instance's.

The codes, the request and response shapes and examples are in the OpenAPI documentation (`/swagger-ui/`, tags
"Instances" and "v2").

When odk_cli can't check an instance, it's refused with `NOT_CHECKED` (a `400`, never a `5xx`, which a load
balancer would take for an unhealthy server) and the ones after it aren't checked: "The server is busy: send it again
later" when it timed out, "This instance can't be checked with this form" otherwise (a form odk_cli fails on).

### With files

A photo or a document is sent as `multipart/form-data`: the JSON in a `payload` part, one part per file. The
question's answer is the part's name.

```bash
curl -X POST "$IASO/api/v2/instances/" -H "Authorization: Bearer $TOKEN" \
  -F 'payload={"instances": [{"form_id": 12, "org_unit_id": 123, "period": "202611",
                                "content": {"head_name": "Alice", "photo": "front.jpg"}}]}' \
  -F "front.jpg=@front.jpg"
```

A file no answer names refuses the request (`errors`); an answer naming a file not sent refuses its instance
(`MISSING_ATTACHMENT`).

Several instances can each have their `photo.jpg`: name each part `<ref>/<file name>`, the answer stays the file
name.

```bash
  -F "row-12/photo.jpg=@house_a.jpg" -F "row-13/photo.jpg=@house_b.jpg"
```

The part named after the file alone, as above, works when no other instance of the request has a file of that
name.

### Entities

`"entity": {"uuid": "…", "entity_type_id": 4}`:

- with the entity type's registration form (its reference form), the instance registers a new entity (the uuid is
  generated if absent, and returned as `entity_uuid`);
- with another form, it follows an existing entity, or one registered earlier in the same request. A deleted
  entity is refused (`CONFLICT`), unless it was merged into another one: the instance is then that one's.

## Read

`GET /api/v2/instances/{id}/` returns an instance in the shape `POST` and `PATCH` take, with `updated_at`.

When the form lists its questions without personal data and you don't have the permission to see the others
(`iaso_submissions_pii`), their answers are removed from `content` and named in `hidden_fields`. `PATCH` then answers
`403`: only a user who sees the whole instance can change it.

## Change

```bash
curl -X PATCH "$IASO/api/v2/instances/456/" \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"content": {"population": "8", "child": [{}, {"child_name": "Eve"}]}, "expected_updated_at": "2026-11-08T10:00:00.123456Z"}'
```

- `content` is merged into the instance: a question sent is set, `null` clears it, a question not sent is left as
  it is. In a repeat, the list gives the repeats by position: `{}` leaves one as it is, a longer list adds repeats
  (each with at least one answer: a `{}` at the end adds none),
  `null` removes one (`"child": [null, {"child_age": "3"}]`: the first child removed, the age is the second's, now the
  first). `"child": null` removes them all. A repeat following a count (`repeat_count`) changes with its count only.
- The answer to the form's location question is the instance's `location`: cleared, the instance has none any more.
- Sending what the instance has already saves nothing: `updated_at` stays, and its validation workflow isn't started
  again.
- `org_unit_id` and `period` can change too; the org unit's values (`current_ou_name`...) follow.
- An instance edited on a phone too: the later edit of the answers wins, whenever the phone synchronises. Changing only
  `org_unit_id` or `period` keeps the answers a phone sends afterwards.
- A deleted instance can't be changed (`400`): restore it first. Nor can an instance approved in its validation
  workflow.
- Changing the answers of an instance pending or rejected in its validation workflow starts the workflow again, as when
  a phone sends it again. Changing only `org_unit_id` or `period` doesn't.
- `expected_updated_at` (optional): refused (`CONFLICT`) if the instance changed since it was read.
- The whole instance must be valid afterwards, but for a problem it already had on a question the `PATCH` doesn't
  answer (saved before its form changed...): reported in `warnings` ("Already in the instance"), left as it is.
  Moved to another version, the instance must be valid.
- `content._version` moves the instance to another version of its form: the questions that version adds can be
  answered in the same `PATCH` (a required one must be), the answers of questions it doesn't have are dropped, each
  reported in `warnings` (`DROPPED`). Repeats are removed in another `PATCH`.
- Files: multipart as for `POST`. A photo answer can also name a file the instance has (as `GET` returns it); a new
  file must have a name the instance's files don't (`CONFLICT`). A file no answer names any more (replaced,
  cleared, its repeat removed) is marked deleted, as after an edit in Enketo.
- `?dry_run=true`: answers the instance as it would be, saves nothing.
- Answers `{"instance": {...}, "warnings": [...]}`, or `400` with `{"errors": [...]}`; `import_id` as for `POST`:
  every `PATCH` is kept too.
