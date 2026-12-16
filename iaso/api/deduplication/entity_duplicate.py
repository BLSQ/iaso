import math
import xml.etree.ElementTree as ET

from copy import copy, deepcopy
from logging import getLogger
from typing import Optional
from uuid import UUID, uuid4

import defusedxml.ElementTree as DefusedET

from django.contrib.auth.models import User
from django.core.files.base import ContentFile
from django.db import transaction
from django.db.models import Q
from django.http import JsonResponse
from django.utils.text import slugify
from django_filters.rest_framework import DjangoFilterBackend  # type: ignore
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import permissions, serializers, status
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response

import iaso.api.deduplication.filters as dedup_filters  # type: ignore
import iaso.models.base as base

from hat.audit.models import ENTITY_DUPLICATE_DISCARD, ENTITY_DUPLICATE_MERGE, log_modification
from iaso.api.common import HasPermission, ModelViewSet
from iaso.api.deduplication.serializers import BulkIgnoreRequestSerializer
from iaso.api.workflows.serializers import find_question_by_name
from iaso.models import Entity, EntityDuplicate, EntityDuplicateAnalyzis, EntityType, Form, Instance, InstanceFile
from iaso.models.deduplication import (  # type: ignore
    TypeOfRelation,
    ValidationStatus,  # type: ignore  # type: ignore
)
from iaso.permissions.core_permissions import (
    CORE_ENTITIES_DUPLICATES_READ_PERMISSION,
    CORE_ENTITIES_DUPLICATES_WRITE_PERMISSION,
)
from iaso.utils.emoji import fix_emoji
from iaso.utils.pii import filter_submission_json, get_allowed_fields, is_field_allowed


logger = getLogger(__name__)


class EntityDuplicateNestedFormSerializer(serializers.ModelSerializer):
    class Meta:
        model = Form
        fields = ["id", "name"]


class EntityDuplicateNestedEntityTypeSerializer(serializers.ModelSerializer):
    class Meta:
        model = EntityType
        fields = ["id", "name"]


class EntityDuplicatedNestedOrgunitSerializer(serializers.ModelSerializer):
    class Meta:
        model = base.OrgUnit
        fields = ["id", "name"]


class EntityDuplicatedNestedEntitySerializer(serializers.ModelSerializer):
    org_unit = EntityDuplicatedNestedOrgunitSerializer(source="attributes.org_unit")
    json = serializers.DictField(source="attributes.json")

    class Meta:
        model = Entity
        fields = ["id", "created_at", "updated_at", "org_unit", "json"]

    def to_representation(self, instance):
        data = super().to_representation(instance)
        request = self.context.get("request")
        if instance.attributes:
            data["json"] = filter_submission_json(
                data.get("json"), instance.attributes.form, request.user if request else None
            )
        return data


class EntityDuplicateNestedAnalyzisSerializer(serializers.ModelSerializer):
    analyze_id = serializers.IntegerField(source="id")
    type = serializers.CharField(source="algorithm")
    the_fields = serializers.SerializerMethodField()

    def get_the_fields(self, obj):
        return obj.metadata["fields"]

    class Meta:
        model = EntityDuplicateAnalyzis
        fields = ["analyze_id", "created_at", "finished_at", "the_fields", "type"]


# credit https://stackoverflow.com/questions/53847404/how-to-check-uuid-validity-in-python
def is_UUID(value, version=4):
    if isinstance(value, str):
        return False
    try:
        uuid_obj = UUID(value, version=version)
    except ValueError:
        return False
    return str(uuid_obj) == value


class EntityDuplicateSerializer(serializers.ModelSerializer):
    entity_type = EntityDuplicateNestedEntityTypeSerializer(source="entity1.entity_type")
    form = EntityDuplicateNestedFormSerializer(source="entity1.entity_type.reference_form")
    the_fields = serializers.SerializerMethodField()
    entity1 = EntityDuplicatedNestedEntitySerializer()
    entity2 = EntityDuplicatedNestedEntitySerializer()
    analyzis = serializers.SerializerMethodField()
    similarity = serializers.SerializerMethodField()
    similarity_star = serializers.SerializerMethodField()
    ignored = serializers.SerializerMethodField()
    ignored_reason = serializers.SerializerMethodField()
    merged = serializers.SerializerMethodField()

    def get_analyzis(self, obj):
        return [EntityDuplicateNestedAnalyzisSerializer(obj.analyze).data]

    def get_ignored(self, obj):
        return obj.validation_status == ValidationStatus.IGNORED

    def get_merged(self, obj):
        return obj.validation_status == ValidationStatus.VALIDATED

    def get_ignored_reason(self, obj):
        if "ignored_reason" in obj.metadata:
            return obj.metadata["ignored_reason"]
        return ""

    def get_similarity(self, obj):
        return obj.similarity_score

    def get_similarity_star(self, obj):
        return math.floor(obj.similarity_score / 20.0)

    def get_the_fields(self, obj):
        the_fields = obj.analyze.metadata["fields"]

        ret_val = []
        etype = obj.entity1.entity_type
        ref_form = etype.reference_form
        possible_fields = ref_form.possible_fields

        for f in the_fields:
            the_q = find_question_by_name(f, possible_fields)
            if the_q is not None:
                ret_val.append({"field": the_q["name"], "label": the_q["label"], "type": the_q["type"]})

        return ret_val

    class Meta:
        model = EntityDuplicate
        fields = [
            "id",
            "entity_type",
            "form",
            "the_fields",
            "entity1",
            "entity2",
            "analyzis",
            "similarity",
            "similarity_star",
            "ignored",
            "ignored_reason",
            "merged",
        ]


# Trypelim-specific
class EntityDuplicateManualSerializer(serializers.Serializer):
    """Serializer for the manual entities duplicate endpoint."""

    entity1_id = serializers.CharField(required=True, help_text="ID or UUID of the first entity")
    entity2_id = serializers.CharField(required=True, help_text="ID or UUID of the second entity")

    def validate(self, data):
        request = self.context.get("request")
        user_account = request.user.iaso_profile.account

        def resolve_entity(value):
            """Resolve entities by id or uuid."""
            if str(value).isdigit():
                return Entity.objects.filter(pk=int(value), account=user_account).first()
            return Entity.objects.filter(uuid=value, account=user_account).first()

        entity_1 = resolve_entity(data["entity1_id"])
        entity_2 = resolve_entity(data["entity2_id"])

        if not entity_1:
            raise serializers.ValidationError(
                {"entity1_id": f"Entity not found or not accessible: {data['entity1_id']}"}
            )

        if not entity_2:
            raise serializers.ValidationError(
                {"entity2_id": f"Entity not found or not accessible: {data['entity2_id']}"}
            )

        if entity_1.pk == entity_2.pk:
            raise serializers.ValidationError("You cannot mark an entity as a duplicate of itself.")

        if entity_1.entity_type != entity_2.entity_type:
            raise serializers.ValidationError("Entities must be of the same Entity Type to be duplicates.")

        return {"entity1": entity_1, "entity2": entity_2}


class EntityDuplicatePostAnswerSerializer(serializers.Serializer):
    entity1_id = serializers.IntegerField(required=True)
    entity2_id = serializers.IntegerField(required=True)
    new_entity_id = serializers.IntegerField(required=False)
    ignored = serializers.BooleanField(required=False, default=False)
    deleted_entity_id = serializers.IntegerField(required=False)


def merge_attributes(e1: Entity, e2: Entity, new_entity_uuid: UUID, merge_def: dict):
    new_uuid = uuid4()
    att1: Optional[Instance] = e1.attributes
    att2: Optional[Instance] = e2.attributes

    if att1 is None or att2 is None or att1.form is None or att2.form is None:
        raise Exception("One of the entities has no attributes")

    lookup = {e1.pk: att1, e2.pk: att2}

    root = _xmlfile_to_element(att1.file)

    for field_name, e_id in merge_def.items():
        the_val = lookup[e_id].json.get(field_name, None)
        if the_val is not None:
            try:
                the_field = root.find(".//" + field_name)
                if the_field is not None:
                    the_field.text = str(the_val)
            except Exception as e:
                logger.exception("Error updating xml field %s: %s", field_name, e)

    entity_uuid = root.find("entityUuid")
    if entity_uuid is not None:
        entity_uuid.text = str(new_entity_uuid)

    meta_instance_id = root.find("meta/instanceID")
    if meta_instance_id is not None:
        meta_instance_id.text = "uuid:" + str(new_uuid)

    new_xml_string = ET.tostring(root, encoding="utf-8", xml_declaration=False)
    new_xml_content = ContentFile(new_xml_string)  # .decode("utf-8")

    new_file_name = f"{slugify(att1.form.name)}_{new_uuid}_merged_{e1.pk}-{e2.pk}.xml"  # type: ignore
    new_attributes = deepcopy(att1)
    new_attributes.uuid = new_uuid  # type: ignore
    new_attributes.entity_id = None
    new_attributes.file_name = new_file_name
    new_attributes.pk = None
    new_attributes.json = None
    new_attributes.file.save(new_file_name, new_xml_content, save=True)  # saves the model here
    new_attributes.get_and_save_json_of_xml()

    files_to_copy = InstanceFile.objects.filter(instance__in=[att1, att2])
    for file in files_to_copy:
        InstanceFile.objects.create(instance=new_attributes, file=file.file, name=file.name)

    return new_attributes


def copy_instance(inst: Instance, new_entity: Entity):
    new_uuid = uuid4()
    new_inst = deepcopy(inst)

    if inst.form is None:
        raise Exception("Instance has no form")

    root = _xmlfile_to_element(inst.file)

    entity_uuid = root.find("entityUuid")
    if entity_uuid is not None:
        entity_uuid.text = str(new_entity.uuid)

    meta_instance_id = root.find("meta/instanceID")
    if meta_instance_id is not None:
        meta_instance_id.text = "uuid:" + str(new_uuid)

    new_xml_string = ET.tostring(root, encoding="utf-8", xml_declaration=False)
    new_xml_content = ContentFile(new_xml_string)  # .decode("utf-8")

    new_inst.pk = None
    new_inst.entity = new_entity
    new_inst.uuid = new_uuid  # type: ignore
    new_inst.json = None
    new_inst.file_name = f"{slugify(inst.form.name)}_{new_uuid}.xml"
    new_inst.file.save(new_inst.file_name, new_xml_content, save=True)
    new_inst.get_and_save_json_of_xml()

    files_to_copy = InstanceFile.objects.filter(instance=inst)
    for file in files_to_copy:
        file.pk = None
        file.instance = new_inst
        file.save()

    return new_inst


def _xmlfile_to_element(file):
    """
    Read XML file, sanitize content to support emoji, and return a parsed Element
    (xml.etree.ElementTree.Element)
    """
    raw_content = file.read().decode("utf-8")
    fixed_content = fix_emoji(raw_content).decode("utf-8")

    return DefusedET.fromstring(fixed_content)


def merge_entities(e1: Entity, e2: Entity, merge_def: dict, current_user: User):
    new_entity_uuid = uuid4()
    new_attributes = merge_attributes(e1, e2, new_entity_uuid, merge_def)

    new_entity = Entity.objects.create(
        name=e1.name,
        entity_type=e1.entity_type,
        account=e1.account,
        attributes=new_attributes,
        uuid=new_entity_uuid,
    )

    new_entity.save()
    new_attributes.entity = new_entity
    new_attributes.save()

    for inst in e1.instances.exclude(id=e1.attributes_id):
        copy_instance(inst, new_entity)

    for inst in e2.instances.exclude(id=e2.attributes_id):
        copy_instance(inst, new_entity)

    instances_to_soft_delete = [
        e1.attributes,
        e2.attributes,
        *e1.instances.all(),
        *e2.instances.all(),
    ]
    for inst in set(instances_to_soft_delete):  # use set() to remove duplicates
        original = copy(inst)
        inst.soft_delete()
        log_modification(original, inst, ENTITY_DUPLICATE_MERGE, user=current_user)

    e1.merged_to = new_entity
    e1.save()
    e2.merged_to = new_entity
    e2.save()

    e1.delete()
    e2.delete()

    return new_entity


# Account feature flag: duplicates are resolved by soft deleting one of the two entities, instead of merging them
ENTITY_DUPLICATES_SOFT_DELETE = "ENTITY_DUPLICATES_SOFT_DELETE"


def account_soft_deletes_duplicates(account) -> bool:
    return account.feature_flags.filter(code=ENTITY_DUPLICATES_SOFT_DELETE).exists()


def lock_pending_duplicate(account, e1: Entity, e2: Entity) -> EntityDuplicate:
    """
    Lock both entities and their duplicate pair until the end of the transaction, so that two concurrent
    decisions (merge, ignore, soft delete) on the same entities can't both apply.
    Raise a ValidationError if an entity is already deleted or the pair isn't pending anymore.
    """
    entity_ids = sorted([e1.pk, e2.pk])
    entities = list(
        Entity.objects_include_deleted.filter(account=account).select_for_update().filter(pk__in=entity_ids)
    )
    for entity in entities:
        if entity.deleted_at is not None:
            raise serializers.ValidationError(f"Entity {entity.pk} was already merged or deleted")

    try:
        ed = EntityDuplicate.objects.filter_for_account(account).select_for_update().get(entity1=e1, entity2=e2)
    except EntityDuplicate.DoesNotExist:
        try:
            ed = EntityDuplicate.objects.filter_for_account(account).select_for_update().get(entity2=e1, entity1=e2)
        except EntityDuplicate.DoesNotExist:
            raise serializers.ValidationError("This duplicate does not exist for your account") from None

    if ed.validation_status != ValidationStatus.PENDING:
        raise serializers.ValidationError("This duplicate has already been validated or ignored")
    return ed


class EntityDuplicatePairSerializer(serializers.Serializer):
    """The two entities of a duplicate pair."""

    entity1_id = serializers.IntegerField(required=True)
    entity2_id = serializers.IntegerField(required=True)

    def validate(self, data):
        request = self.context.get("request")
        user = request.user
        account = user.iaso_profile.account

        if data["entity1_id"] == data["entity2_id"]:
            raise serializers.ValidationError("Entities 1 and 2 must be different")

        try:
            entity1 = Entity.objects_include_deleted.get(pk=data["entity1_id"], account=account)
        except Entity.DoesNotExist:
            logger.exception(f"Entity duplicate decision failed: entity 1 does not exist: {data}")
            raise serializers.ValidationError("Entity 1 does not exist") from None

        if entity1.deleted_at is not None:
            raise serializers.ValidationError("Entity 1 is already deleted or merged")

        try:
            entity2 = Entity.objects_include_deleted.get(pk=data["entity2_id"], account=account)
        except Entity.DoesNotExist:
            logger.exception(f"Entity duplicate decision failed: entity 2 does not exist: {data}")
            raise serializers.ValidationError("Entity 2 does not exist") from None

        if entity2.deleted_at is not None:
            raise serializers.ValidationError("Entity 2 is already deleted or merged")

        if entity1.entity_type != entity2.entity_type:
            logger.exception(f"Entity duplicate decision failed: Entities must be of the same type: {data}")
            raise serializers.ValidationError("Entities must be of the same type")

        return {**data, "entity1": entity1, "entity2": entity2}


class EntityDuplicatePostSerializer(EntityDuplicatePairSerializer):
    """
    Resolve a pending duplicate pair, depending on `action`:
    - `merge`: merge both entities into a new one (`merge` picks, per field, the entity to take the value from).
    - `ignore`: they aren't duplicates (optional `reason`).
    - `discard_entity`: soft delete one of the two (`entity_to_discard_id`) with all its submissions.
    """

    MERGE = "merge"
    IGNORE = "ignore"
    DISCARD_ENTITY = "discard_entity"

    action = serializers.ChoiceField(choices=[MERGE, IGNORE, DISCARD_ENTITY], required=False)
    merge = serializers.DictField(child=serializers.IntegerField(), required=False)
    ignore = serializers.BooleanField(required=False, default=False)
    reason = serializers.CharField(required=False, allow_blank=True, allow_null=True)
    entity_to_discard_id = serializers.IntegerField(required=False)

    def validate(self, data):
        data = super().validate(data)
        account = self.context.get("request").user.iaso_profile.account
        soft_deletes = account_soft_deletes_duplicates(account)

        action = data.get("action")
        if action is None:  # default for older clients
            action = self.IGNORE if data["ignore"] else self.MERGE
        elif data["ignore"] and action != self.IGNORE:
            raise serializers.ValidationError("`ignore: true` can only be used with the `ignore` action")

        if action != self.MERGE and "merge" in data:
            raise serializers.ValidationError("`merge` can only be used with the `merge` action")
        if action != self.DISCARD_ENTITY and "entity_to_discard_id" in data:
            raise serializers.ValidationError(
                "`entity_to_discard_id` can only be used with the `discard_entity` action"
            )

        if action == self.MERGE:
            if soft_deletes:
                raise PermissionDenied("Duplicates are soft deleted instead of merged for this account.")
            if "merge" not in data:
                raise serializers.ValidationError("`merge` is required to merge entities")
            self.check_merge_definition(data)
        elif action == self.DISCARD_ENTITY:
            if not soft_deletes:
                raise PermissionDenied("This feature is disabled for your account.")
            if data.get("entity_to_discard_id") not in (data["entity1_id"], data["entity2_id"]):
                raise serializers.ValidationError("`entity_to_discard_id` must be one of the two entities")

        return {
            "action": action,
            "entity1": data["entity1"],
            "entity2": data["entity2"],
            "merge": data.get("merge"),
            "reason": data.get("reason") or "",
            "entity_to_discard_id": data.get("entity_to_discard_id"),
        }

    def check_merge_definition(self, data):
        possible_fields = data["entity1"].entity_type.reference_form.possible_fields
        for kk, vv in data["merge"].items():
            if vv != data["entity1_id"] and vv != data["entity2_id"]:
                raise serializers.ValidationError("The merge must be done with one of the two entities")
            if find_question_by_name(kk, possible_fields) is None:
                raise serializers.ValidationError(f"Question {kk} does not exist in the reference form")

    @transaction.atomic
    def create(self, validated_data):
        e1 = validated_data["entity1"]
        e2 = validated_data["entity2"]
        user = self.context.get("request").user

        # acquire row-level lock on the EntityDuplicate and both Entities
        ed = lock_pending_duplicate(user.iaso_profile.account, e1, e2)

        if validated_data["action"] == self.IGNORE:
            return self.ignore_duplicate(ed, e1, e2, validated_data["reason"])
        if validated_data["action"] == self.DISCARD_ENTITY:
            return self.discard_entity(e1, e2, validated_data["entity_to_discard_id"], user)
        return self.merge_duplicate(ed, e1, e2, validated_data["merge"], user)

    @staticmethod
    def ignore_duplicate(ed, e1, e2, reason):
        ed.validation_status = ValidationStatus.IGNORED
        ed.metadata["ignored_reason"] = reason
        ed.save()
        return {"ignored": True, "entity1_id": e1.pk, "entity2_id": e2.pk}

    @staticmethod
    def discard_entity(e1, e2, entity_to_discard_id, user):
        entity = e1 if entity_to_discard_id == e1.pk else e2
        # Also removes the pending pairs of the entity, this one included
        entity.soft_delete_with_instances_and_pending_duplicates(audit_source=ENTITY_DUPLICATE_DISCARD, user=user)
        return {"deleted_entity_id": entity.pk, "entity1_id": e1.pk, "entity2_id": e2.pk}

    @staticmethod
    def merge_duplicate(ed, e1, e2, merge_def, current_user):
        new_entity = merge_entities(e1, e2, merge_def, current_user)

        # Leave audit trail from both entity reference forms to the new merged one
        log_modification(
            e1.attributes,
            new_entity.attributes,
            ENTITY_DUPLICATE_MERGE,
            user=current_user,
        )
        log_modification(
            e2.attributes,
            new_entity.attributes,
            ENTITY_DUPLICATE_MERGE,
            user=current_user,
        )

        # needs to add the id of the new entity as metadata to the entity duplicate
        ed.metadata["new_entity_id"] = new_entity.pk
        ed.validation_status = ValidationStatus.VALIDATED
        ed.save()

        # Update existing EntityDuplicate records that reference e1 or e2
        # while avoiding the uniqueness constraint
        duplicates_to_update = (
            EntityDuplicate.objects.filter(validation_status=ValidationStatus.PENDING)
            .exclude(pk=ed.pk)
            .filter(Q(entity1=e1) | Q(entity2=e1) | Q(entity1=e2) | Q(entity2=e2))
        )
        for duplicate in duplicates_to_update:
            if duplicate.entity1_id in (e1.pk, e2.pk):
                duplicate.entity1 = new_entity
            if duplicate.entity2_id in (e1.pk, e2.pk):
                duplicate.entity2 = new_entity

            if duplicate.entity1_id == duplicate.entity2_id:
                duplicate.delete()
                continue

            if (
                EntityDuplicate.objects.exclude(pk=duplicate.pk)
                .filter(
                    Q(entity1=duplicate.entity1, entity2=duplicate.entity2)
                    | Q(entity1=duplicate.entity2, entity2=duplicate.entity1)
                )
                .exists()
            ):
                duplicate.delete()
            else:
                duplicate.save()

        return {"new_entity_id": new_entity.pk, "entity1_id": e1.pk, "entity2_id": e2.pk}


duplicate_detail_entities_param = OpenApiParameter(
    name="entities",
    location=OpenApiParameter.QUERY,
    description="Comma separated list of 2 entity ids to retrieve the duplicate about",
    required=True,
    type=OpenApiTypes.STR,
)


@extend_schema(tags=["Entity duplicates"])
class EntityDuplicateViewSet(ModelViewSet):
    """
    Entity Duplicates API.

    - `GET /api/entityduplicates/` retrieve potentially duplicated entities
    - `GET /api/entityduplicates/<pk>/` retrieve details about a potential duplicate
    - `POST /api/entityduplicates/` merge duplicate entities, ignore the match, or discard one of the entities
    """

    filter_backends = [
        dedup_filters.EntitiesFilterBackend,
        dedup_filters.IgnoredMergedFilterBackend,
        dedup_filters.SubmitterFilterBackend,
        dedup_filters.SubmitterTeamFilterBackend,
        dedup_filters.EntityIdFilterBackend,
        dedup_filters.EntitySearchFilterBackend,
        dedup_filters.AlgorithmFilterBackend,
        dedup_filters.AnalyzeFilterBackend,
        dedup_filters.EntityTypeFilterBackend,
        dedup_filters.SimilarityFilterBackend,
        dedup_filters.FormFilterBackend,
        dedup_filters.OrgUnitFilterBackend,
        dedup_filters.StartEndDateFilterBackend,
        dedup_filters.CustomOrderingFilter,
        DjangoFilterBackend,
    ]

    model = EntityDuplicate
    ordering_fields = ["created_at", "similarity_score", "id", "similarity_star"]
    permission_classes = [permissions.IsAuthenticated, HasPermission(CORE_ENTITIES_DUPLICATES_READ_PERMISSION)]
    serializer_class = EntityDuplicateSerializer

    def get_permissions(self):
        perms = super().get_permissions()
        if self.action == "create":  # merge or ignore
            perms.append(HasPermission(CORE_ENTITIES_DUPLICATES_WRITE_PERMISSION)())
        return perms

    def get_queryset(self):
        user_account = self.request.user.iaso_profile.account
        qs = EntityDuplicate.objects.filter_for_account(user_account)

        qs = qs.exclude(validation_status=ValidationStatus.PENDING, entity1__deleted_at__isnull=False).exclude(
            validation_status=ValidationStatus.PENDING, entity2__deleted_at__isnull=False
        )
        qs = qs.select_related(
            "analyze",
            "entity1__entity_type__reference_form",
            "entity1__attributes__org_unit",
            "entity2__attributes__org_unit",
        )
        return qs

    @extend_schema(parameters=[duplicate_detail_entities_param])
    @action(detail=False, methods=["get"], url_path="detail", pagination_class=None, filter_backends=[])
    def detail_view(self, request):
        """
        Retrieve details about a potential duplicate.

        `GET /api/entityduplicates/detail/?entities=A,B`

        For all the 'fields' of the analyzis it will return
        {
        "the_field": {
            "field": string, // The key of the field
            label: string | { "English": string, "French":string } // either a string or an object with the translations
            },
        "entity1":{
            "value":string | number| boolean, // I think the value types cover what we can expect
            "id": int // The id of the entity
            },
        "entity2":{
            "value":string |number|boolean,
            "id": int
            }
        "final":{
            "value"?:string |number|boolean, // No value if the entities mismatch
            "id"?: int // The value of the entity it was taken from
            }
        }
        So basically it returns an array of those objects
        """
        try:
            entities = request.GET.get("entities", "").split(",")
            entity1_id = int(entities[0])
            entity2_id = int(entities[1])
        except (ValueError, IndexError) as e:
            raise ValidationError(
                "Entities parameter is required and must be a comma separated list of 2 entities IDs."
            ) from e

        duplicate = (
            self.get_queryset()
            .filter(
                Q(entity1__pk=entity1_id, entity2__pk=entity2_id) | Q(entity1__pk=entity2_id, entity2__pk=entity1_id)
            )
            .first()
        )

        if not duplicate:
            return Response(status=status.HTTP_404_NOT_FOUND, data={"error": "Entity duplicate not found."})

        # we need to create the expected answer from all the fields
        # we need to get the fields from the analyze
        analyze = duplicate.analyze
        entity_type_id = analyze.metadata["entity_type_id"]

        try:
            et = EntityType.objects.get(pk=int(entity_type_id))
        except EntityType.DoesNotExist:
            return Response(status=status.HTTP_404_NOT_FOUND, data={"error": "EntityType not found."})

        fields_data = []

        allowed_fields = get_allowed_fields(et.reference_form, request.user)
        possible_fields = [f for f in et.reference_form.possible_fields if is_field_allowed(f["name"], allowed_fields)]

        e1_json = duplicate.entity1.attributes.json
        e2_json = duplicate.entity2.attributes.json

        for the_q in possible_fields:
            try:
                e1_val = e1_json[the_q["name"]]
                # FIXME: find a better way to exclude the instance id
                if "uuid" in e1_val:
                    continue
                if is_UUID(e1_val):
                    continue
            except Exception:
                e1_val = "Not Found"

            try:
                e2_val = e2_json[the_q["name"]]
            except Exception:
                e2_val = "Not Found"

            fields_data.append(
                {
                    "the_field": {
                        "field": the_q["name"],
                        "label": the_q["label"],
                    },
                    "entity1": {
                        "value": e1_val,
                        "id": duplicate.entity1.id,
                    },
                    "entity2": {
                        "value": e2_val,
                        "id": duplicate.entity2.id,
                    },
                    "final": {
                        "value": e1_val if e1_val == e2_val else "",  # this needs to be fixed !
                        "id": duplicate.entity1.id,  # this needs to be fixed !
                    },
                }
            )

        version1 = duplicate.entity1.attributes.get_form_version()
        version2 = duplicate.entity2.attributes.get_form_version()

        if not version1:
            return Response(
                status=status.HTTP_404_NOT_FOUND,
                data={"error": f"No form version for attibutes of entity {duplicate.entity1.pk}"},
            )

        if not version2:
            return Response(
                status=status.HTTP_404_NOT_FOUND,
                data={"error": f"No form version for attibutes of entity {duplicate.entity2.pk}"},
            )

        return_data = {
            "fields": fields_data,
            "descriptor1": version1.get_or_save_form_descriptor(),
            "descriptor2": version2.get_or_save_form_descriptor(),
        }

        return JsonResponse(return_data, safe=False)

    @extend_schema(request=EntityDuplicatePostSerializer)
    @transaction.atomic
    def create(self, request, pk=None, *args, **kwargs):
        """
        POST /api/entityduplicates/
        {
            "entity1_id": Int,
            "entity2_id": Int,
            "action": "merge" | "ignore" | "discard_entity",
            // action "merge": the entity to take each field's value from
            "merge": {
                "key1": "entity1_id",
                "key2": "entity2_id",
                ...
            },
            // action "ignore"
            "reason": "optional reason",
            // action "discard_entity": one of the two entities
            "entity_to_discard_id": Int
        }

        When merging, a new entity is created with merged attributes and a full set of copied Instances.
        Discarding soft deletes the entity with all its submissions.

        The ENTITY_DUPLICATES_SOFT_DELETE feature flag decides between merge (without the flag) and
        discard_entity (with it).
        """

        serializer = EntityDuplicatePostSerializer(data=request.data, context={"request": request})

        serializer.is_valid(raise_exception=True)
        res = serializer.save()

        return_data = EntityDuplicatePostAnswerSerializer(res).data

        return Response(return_data)

    @action(
        methods=["POST"], detail=False, permission_classes=[HasPermission(CORE_ENTITIES_DUPLICATES_WRITE_PERMISSION)]
    )
    def bulk_ignore(self, request, pk=None, *args, **kwargs):
        serializer = BulkIgnoreRequestSerializer(data=request.data, context=self.get_serializer_context())
        serializer.is_valid(raise_exception=True)
        queryset = self.filter_queryset(self.get_queryset()).filter(validation_status=ValidationStatus.PENDING)
        if serializer.validated_data["select_all"]:
            queryset = queryset.exclude(id__in=request.data.get("unselected_ids"))
        else:
            queryset = queryset.filter(id__in=request.data.get("selected_ids"))
        queryset.update(validation_status=ValidationStatus.IGNORED)
        return Response(status=status.HTTP_204_NO_CONTENT)

    # Trypelim-specific endpoint
    @action(
        detail=False, methods=["post"], permission_classes=[HasPermission(CORE_ENTITIES_DUPLICATES_WRITE_PERMISSION)]
    )
    def manual(self, request):
        """Manually designate two entities as duplicates."""
        serializer = EntityDuplicateManualSerializer(data=request.data, context={"request": request})
        serializer.is_valid(raise_exception=True)

        entity1 = serializer.validated_data["entity1"]
        entity2 = serializer.validated_data["entity2"]

        existing_duplicate = EntityDuplicate.objects.filter(
            Q(entity1=entity1, entity2=entity2) | Q(entity1=entity2, entity2=entity1)
        ).first()

        if existing_duplicate:
            # If it exists, we just return the IDs so the frontend can redirect
            return Response({"entity1_id": existing_duplicate.entity1.pk, "entity2_id": existing_duplicate.entity2.pk})

        if entity1.pk < entity2.pk:
            entity2, entity1 = entity1, entity2

        # A duplicate needs an analysis: its fields are the ones compared on the duplicate details page.
        # Use the latest analysis of the entities' type in their account.
        entity_type_id = entity1.entity_type_id
        analysis = (
            EntityDuplicateAnalyzis.objects.filter(task__account=entity1.account)
            .filter(Q(metadata__entity_type_id=entity_type_id) | Q(metadata__entity_type_id=str(entity_type_id)))
            .order_by("-created_at", "-id")
            .first()
        )
        if analysis is None:
            return Response(
                {"error": "No deduplication analysis for this entity type: run one before linking duplicates."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        new_duplicate = EntityDuplicate.objects.create(
            entity1=entity1,
            entity2=entity2,
            validation_status=ValidationStatus.PENDING,
            type_of_relation=TypeOfRelation.DUPLICATE,
            similarity_score=90,
            metadata={
                "creation_reason": "manual",
                "created_by_user_id": request.user.pk,
            },
            analyze=analysis,
        )

        return Response(
            {"entity1_id": new_duplicate.entity1.pk, "entity2_id": new_duplicate.entity2.pk},
            status=status.HTTP_201_CREATED,
        )
