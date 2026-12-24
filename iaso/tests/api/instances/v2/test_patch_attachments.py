import copy
import json

from django.core.files.uploadedfile import SimpleUploadedFile
from rest_framework import status

from hat.api_import.models import APIImport
from iaso import models as m
from iaso.tests.api.instances.v2.fixtures import (
    HOUSEHOLD_SURVEY,
    URL,
    InstancesV2TestCase,
    create_form_version,
    requires_odk_cli,
)


def jpeg(name):
    return SimpleUploadedFile(name, b"\xff\xd8\xff" + name.encode(), content_type="image/jpeg")


@requires_odk_cli
class InstancesV2PatchAttachmentsTestCase(InstancesV2TestCase):
    def setUp(self):
        super().setUp()
        self.instance = self.create()

    def patch_multipart(self, body, files, query=""):
        return self.client.patch(
            f"{URL}{self.instance.id}/{query}", {"payload": json.dumps(body), **files}, format="multipart"
        )

    def files(self):
        return sorted(self.instance.instancefile_set.values_list("name", "file"))

    def assertRefused(self, response, expected_errors):
        files_before = self.files()
        data = self.assertJSONResponse(response, status.HTTP_400_BAD_REQUEST)
        self.assertEqual([(error["code"], error["field"]) for error in data["errors"]], expected_errors)
        self.assertEqual(self.files(), files_before, "no file attached")
        self.instance.refresh_from_db()
        self.assertEqual(self.instance.json["photo"], "")

    def test_a_new_photo(self):
        # the part named as the answer, the file's own name another
        response = self.patch_multipart({"content": {"photo": "front.jpg"}}, {"front.jpg": jpeg("IMG_0002.jpg")})

        data = self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertResponseCompliantToSwagger(data, "InstanceV2PatchResponse")
        self.instance.refresh_from_db()
        self.assertEqual(self.instance.json["photo"], "front.jpg")
        attachment = self.instance.instancefile_set.get()
        self.assertEqual(attachment.name, "front.jpg")
        self.assertEqual(attachment.file.read(), b"\xff\xd8\xffIMG_0002.jpg")
        self.assertEqual(
            APIImport.objects.get(id=data["import_id"]).json_body["attachments"][0]["name"], "front.jpg", "audited"
        )

    def test_a_file_missing_is_attached_with_the_same_answer(self):
        body, files = {"content": {"photo": "front.jpg"}}, {"front.jpg": jpeg("front.jpg")}
        self.assertJSONResponse(self.patch_multipart(body, files), status.HTTP_200_OK)
        # as when its upload failed
        self.instance.instancefile_set.all().delete()

        self.assertJSONResponse(self.patch_multipart(body, {"front.jpg": jpeg("front.jpg")}), status.HTTP_200_OK)

        self.assertEqual([name for name, _ in self.files()], ["front.jpg"])

    def test_a_file_the_instance_has(self):
        self.assertJSONResponse(
            self.patch_multipart({"content": {"photo": "front.jpg"}}, {"front.jpg": jpeg("front.jpg")}),
            status.HTTP_200_OK,
        )
        files = self.files()
        read = self.assertJSONResponse(self.client.get(f"{URL}{self.instance.id}/"), status.HTTP_200_OK)

        # sent back as read, as JSON
        data = self.assertJSONResponse(
            self.client.patch(
                f"{URL}{self.instance.id}/", {"content": {**read["content"], "head_name": "Alicia"}}, format="json"
            ),
            status.HTTP_200_OK,
        )

        self.assertEqual(data["instance"]["content"]["photo"], "front.jpg")
        self.assertEqual(self.files(), files, "no file added")

        # another file under that name: which one would it mean?
        response = self.patch_multipart({"content": {"population": 4}}, {"front.jpg": jpeg("front.jpg")})
        data = self.assertJSONResponse(response, status.HTTP_400_BAD_REQUEST)
        self.assertEqual([(e["code"], e["field"]) for e in data["errors"]], [("INVALID", "front.jpg")])
        response = self.patch_multipart({"content": {"photo": "front.jpg"}}, {"front.jpg": jpeg("front.jpg")})
        data = self.assertJSONResponse(response, status.HTTP_400_BAD_REQUEST)
        self.assertEqual([(e["code"], e["field"]) for e in data["errors"]], [("CONFLICT", "content.photo")])
        self.assertEqual(self.files(), files)

    def test_a_deleted_file_name_can_be_used_again(self):
        self.assertJSONResponse(
            self.patch_multipart({"content": {"photo": "front.jpg"}}, {"front.jpg": jpeg("front.jpg")}),
            status.HTTP_200_OK,
        )
        self.instance.instancefile_set.update(deleted=True)

        self.assertJSONResponse(
            self.patch_multipart({"content": {"photo": "front.jpg"}}, {"front.jpg": jpeg("new.jpg")}),
            status.HTTP_200_OK,
        )

        self.assertEqual(self.instance.instancefile_set.filter(deleted=False).get().file.read(), b"\xff\xd8\xffnew.jpg")

    def assertFiles(self, expected):
        """`expected`: the instance's files, name -> deleted."""
        self.assertEqual(dict(self.instance.instancefile_set.values_list("name", "deleted")), expected)

    def test_a_file_no_answer_names_any_more_is_deleted(self):
        self.instance.instancefile_set.create(name="audit.csv", file=jpeg("audit.csv"))
        other = self.create(ref="other", period="202612")
        other.instancefile_set.create(name="front.jpg", file=jpeg("front.jpg"))

        def patch(body, **files):
            self.assertJSONResponse(
                self.patch_multipart(body, {f"{k}.jpg": f for k, f in files.items()}), status.HTTP_200_OK
            )

        patch({"content": {"photo": "front.jpg"}}, front=jpeg("a.jpg"))
        patch({"content": {"population": 4}})
        self.assertFiles({"audit.csv": False, "front.jpg": False})
        uploaded_at = self.instance.instancefile_set.get(name="front.jpg").updated_at

        patch({"content": {"photo": "back.jpg"}}, back=jpeg("b.jpg"))
        self.assertFiles({"audit.csv": False, "front.jpg": True, "back.jpg": False})
        self.assertGreater(self.instance.instancefile_set.get(name="front.jpg").updated_at, uploaded_at)

        self.assertJSONResponse(
            self.patch_multipart({"content": {"photo": None}}, {}, query="?dry_run=true"), status.HTTP_200_OK
        )
        self.assertFiles({"audit.csv": False, "front.jpg": True, "back.jpg": False})

        patch({"content": {"photo": None}})
        self.assertFiles({"audit.csv": False, "front.jpg": True, "back.jpg": True})
        self.assertFalse(other.instancefile_set.get().deleted, "another instance's file of the same name")

    def test_the_file_of_a_removed_repeat_is_deleted(self):
        survey = {**copy.deepcopy(HOUSEHOLD_SURVEY), "version": "2026110901"}
        child = next(question for question in survey["children"] if question["name"] == "child")
        child["children"].append({"type": "image", "name": "child_photo", "label": "Photo"})
        create_form_version(self.form, survey)
        children = [{"child_name": name, "child_photo": f"{name}.jpg"} for name in ("Bob", "Eve")]
        self.instance = self.create(period="202612", content={"_version": survey["version"]})
        files = {f"{name}.jpg": jpeg(f"{name}.jpg") for name in ("Bob", "Eve")}
        self.assertJSONResponse(self.patch_multipart({"content": {"child": children}}, files), status.HTTP_200_OK)

        self.assertJSONResponse(self.patch_multipart({"content": {"child": [None, {}]}}, {}), status.HTTP_200_OK)

        self.assertFiles({"Bob.jpg": True, "Eve.jpg": False})

    def test_refused(self):
        self.assertRefused(
            self.patch_multipart({"content": {"photo": "front.jpg"}}, {}), [("MISSING_ATTACHMENT", "content.photo")]
        )
        # a file no answer names
        self.assertRefused(
            self.patch_multipart({"content": {"population": 4}}, {"front.jpg": jpeg("front.jpg")}),
            [("INVALID", "front.jpg")],
        )
        self.assertRefused(
            self.patch_multipart({"period": "202612"}, {"front.jpg": jpeg("front.jpg")}), [("INVALID", "front.jpg")]
        )
        # the instance refused: its file isn't attached
        self.assertRefused(
            self.patch_multipart({"content": {"photo": "front.jpg", "population": -1}}, {"front.jpg": jpeg("a.jpg")}),
            [("CONSTRAINT", "content.population")],
        )

    def test_dry_run_attaches_nothing(self):
        response = self.patch_multipart(
            {"content": {"photo": "front.jpg"}}, {"front.jpg": jpeg("front.jpg")}, query="?dry_run=true"
        )

        data = self.assertJSONResponse(response, status.HTTP_200_OK)
        self.assertEqual(data["instance"]["content"]["photo"], "front.jpg")
        self.assertFalse(m.InstanceFile.objects.exists())
