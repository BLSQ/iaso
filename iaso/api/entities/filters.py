import json
import re

from datetime import datetime
from uuid import UUID

from django.db.models import Exists, OuterRef, Q
from django.db.models.fields.json import KeyTextTransform
from django.db.models.functions import Lower, Trim
from django.utils import timezone
from django_filters.rest_framework import CharFilter, FilterSet, UUIDFilter
from rest_framework import filters
from rest_framework.exceptions import ValidationError

from iaso.api.common import CharInFilter
from iaso.models import Entity, EntityType, Instance, OrgUnit
from iaso.plugins import is_trypelim_plugin_active
from iaso.utils.date_and_time import date_string_to_end_of_day, date_string_to_start_of_day
from iaso.utils.jsonlogic import entities_jsonlogic_to_q
from iaso.utils.pii import (
    ensure_fields_allowed,
    get_allowed_fields,
    is_field_allowed,
    is_field_allowed_in_forms,
    jsonlogic_vars,
    restricted_forms_for_user,
)


# Trypelim-specific: name questions searched by exact (trimmed, case insensitive) match, by annotation name
TRYPELIM_SEARCH_QUESTIONS = {
    "clean_first_name": "first_name",
    "clean_post_name": "post_name",
    "clean_last_name": "last_name",
    "clean_mother_name": "mother_last_name",
}


def restricted_reference_forms(user) -> list:
    """Reference forms of entity types whose personal data (PII) is hidden from this user."""
    forms = restricted_forms_for_user(user)
    if not forms:
        return []
    reference_form_ids = set(
        EntityType.objects.filter(reference_form__in=forms).values_list("reference_form_id", flat=True)
    )
    return [form for form in forms if form.id in reference_form_ids]


def json_search_q(token, restricted_forms):
    """Search in the attributes, only in the questions visible to the user for the forms with PII."""
    if not restricted_forms:
        return Q(attributes__json__icontains=token)
    q = Q(attributes__json__icontains=token) & ~Q(attributes__form__in=restricted_forms)
    for form in restricted_forms:
        form_q = Q()
        for name in form.non_pii_fields or []:
            form_q |= Q(**{f"attributes__json__{name}__icontains": token})
        if form_q:
            q |= Q(attributes__form=form) & form_q
    return q


class EntityFilterSet(FilterSet):
    form_name = CharFilter(field_name="attributes__form__name", lookup_expr="icontains")
    by_uuid = UUIDFilter(field_name="uuid")
    created_by_id = CharFilter(field_name="attributes__created_by_id")
    created_by_team_id = CharFilter(
        field_name=(
            "attributes__created_by__trypelim_profile__team_id"
            if is_trypelim_plugin_active()
            else "attributes__created_by__teams__id"
        )
    )

    entity_type_ids = CharInFilter(field_name="entity_type_id", lookup_expr="in")
    groups = CharInFilter(method="filter_groups")

    orgUnitId = CharFilter(method="filter_org_unit")
    residentOrgUnitId = CharFilter(method="filter_org_unit_resident")

    fields_search = CharFilter(method="filter_fields_search")
    search = CharFilter(method="filter_search")

    class Meta:
        model = Entity
        fields = []

    def filter_groups(self, queryset, name, value):
        # `attributes__org_unit__groups__in=value` (a direct field_name+lookup_expr filter, as this
        # used to be) joins through Group.org_units, a genuine m2m: an org unit routinely belongs to
        # several groups, so filtering by 2+ group ids that a single org unit belongs to would join
        # once per matching membership and duplicate the Entity row. Exists(...) checks membership
        # without joining, so it can't duplicate -- same pattern as EntityDateFilterBackend below.
        return queryset.filter(
            Exists(Instance.objects.filter(pk=OuterRef("attributes_id"), org_unit__groups__in=value))
        )

    def filter_org_unit(self, queryset, name, value):
        try:
            parent = OrgUnit.objects.get(id=value)
            return queryset.filter(attributes__org_unit__path__descendants=parent.path)
        except OrgUnit.DoesNotExist:
            return queryset.none()

    def filter_org_unit_resident(self, queryset, name, value):
        """Trypelim-specific search for the entity's detected residency location."""
        try:
            parent = OrgUnit.objects.get(id=value)
            return queryset.filter(entityvillagestats__org_unit__path__descendants=parent.path)
        except OrgUnit.DoesNotExist:
            return queryset.none()

    def filter_fields_search(self, queryset, name, value):
        try:
            logic = json.loads(value)
            user = getattr(self.request, "user", None)
            json_logic = jsonlogic_vars(logic)
            restricted_forms = restricted_reference_forms(user)
            ensure_fields_allowed(json_logic, restricted_forms, user)
            q, _ = entities_jsonlogic_to_q(logic)
            return queryset.filter(q)
        except (ValueError, json.JSONDecodeError) as e:
            raise ValidationError("Invalid JSON in fields_search") from e

    def filter_search(self, queryset, name, value):
        if value.startswith("ids:"):
            ids = re.findall(r"\d+", value)
            if not ids:
                raise ValidationError(f"Failed parsing ids in search '{value}'")
            return queryset.filter(id__in=ids)

        if value.startswith("uuids:"):
            uuids_re = r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
            uuids = re.findall(uuids_re, value)
            if not uuids:
                raise ValidationError(f"Failed parsing uuids in search '{value}'")
            return queryset.filter(uuid__in=uuids)

        if is_trypelim_plugin_active():
            # Trypelim-specific: autodetect uuids in the search field
            try:
                if str(UUID(value, version=4)) == value:
                    return queryset.filter(uuid=value)
            except ValueError:
                pass

            queryset = queryset.annotate(
                **{
                    annotation: Lower(Trim(KeyTextTransform(question, "attributes__json")))
                    for annotation, question in TRYPELIM_SEARCH_QUESTIONS.items()
                }
            )

            # A name question hidden from the user (PII) is only searched in the entities whose reference form
            # doesn't hide it, otherwise the results would reveal its value.
            user = getattr(self.request, "user", None)
            restricted_forms = restricted_reference_forms(user)
            hiding_forms = {
                annotation: [
                    form for form in restricted_forms if not is_field_allowed(question, get_allowed_fields(form, user))
                ]
                for annotation, question in TRYPELIM_SEARCH_QUESTIONS.items()
            }

            q = Q()
            for token in value.lower().split():
                token_q = Q()
                for annotation, forms in hiding_forms.items():
                    question_q = Q(**{annotation: token})
                    if forms:
                        question_q &= ~Q(attributes__form__in=forms)
                    token_q |= question_q
                q &= token_q
        else:
            user = getattr(self.request, "user", None)
            restricted_forms = restricted_reference_forms(user)
            q = Q()
            for token in value.split():
                q &= Q(name__icontains=token) | json_search_q(token, restricted_forms)
            q |= Q(uuid__icontains=value)

        return queryset.filter(q)


class EntityDateFilterBackend(filters.BaseFilterBackend):
    def filter_queryset(self, request, queryset, view):
        date_from = request.query_params.get("dateFrom", "")
        date_to = request.query_params.get("dateTo", "")

        DATE_FORMAT = "%Y-%m-%d"

        if date_from or date_to:
            try:
                start = date_string_to_start_of_day(date_from, date_format=DATE_FORMAT)
            except ValueError:
                start = timezone.make_aware(datetime.min, timezone.get_default_timezone())

            try:
                end = date_string_to_end_of_day(date_to, date_format=DATE_FORMAT)
            except ValueError:
                end = timezone.make_aware(datetime.max, timezone.get_default_timezone())

            instance_qs = Instance.non_deleted_objects.filter(entity=OuterRef("pk"))
            if is_trypelim_plugin_active():
                # Trypelim-specific: source_created_at is never null
                # so we can simplify this part of the query
                queryset = queryset.filter(Exists(instance_qs.filter(source_created_at__range=(start, end))))
            else:
                queryset = queryset.filter(
                    Exists(
                        instance_qs.filter(
                            Q(source_created_at__isnull=False, source_created_at__range=(start, end))
                            | Q(source_created_at__isnull=True, created_at__range=(start, end))
                        )
                    )
                )

        return queryset


class EntityOrderingFilter(filters.OrderingFilter):
    """Support sorting on the Entity's attributes."""

    def get_ordering(self, request, queryset, view):
        # Accept either parameter, for legacy API compatibility
        ordering = request.query_params.get("order_columns") or request.query_params.get("order")

        if not ordering:
            return super().get_ordering(request, queryset, view)

        if is_trypelim_plugin_active():
            # Trypelim-specific
            # Swap last_saved_instance for entityvillagestats lastest_intance
            ordering = ordering.replace("last_saved_instance", "entityvillagestats__latest_instance")

        # Sort between model fields and attribute fields

        model_fields = {f.name for f in queryset.model._meta.get_fields()}
        model_fields.update(queryset.query.annotations.keys())

        final_ordering = []
        restricted_forms = None  # only looked up when sorting on the attributes

        for field in ordering.split(","):
            field = field.strip()
            if not field:
                continue

            field_name = field.lstrip("-")
            base_field = field_name.split("__")[0]

            if base_field in model_fields:
                final_ordering.append(field)
            else:
                if restricted_forms is None:
                    restricted_forms = restricted_reference_forms(request.user)
                if not is_field_allowed_in_forms(field_name, restricted_forms, request.user):
                    # sorting on a hidden question would reveal its values
                    continue
                prefix = "-" if field.startswith("-") else ""
                final_ordering.append(f"{prefix}attributes__json__{field_name}")

        return final_ordering
