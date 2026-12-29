"""JsonLogic(https://jsonlogic.com/)-related utilities."""

from __future__ import annotations

import operator
import re

from collections import defaultdict
from collections.abc import Iterator
from typing import Any, Callable

from django.db.models import Exists, OuterRef, Q, QuerySet, Transform
from django.db.models.expressions import NegatedExpression
from django.db.models.fields.json import JSONField, KeyTransform, KeyTransformTextLookupMixin


# JsonLogic operator to Django lookup mappings
# These map JsonLogic operators to Django field lookup names
COMPARISON_OPERATOR_LOOKUPS = {
    "==": "exact",
    "!=": "exact",
    ">": "gt",
    ">=": "gte",
    "<": "lt",
    "<=": "lte",
}

# Extended lookups that include the "in" operator for string containment
EXTENDED_OPERATOR_LOOKUPS = {
    **COMPARISON_OPERATOR_LOOKUPS,
    "in": "icontains",
}
JSON_ANNOTATED_FIELD_ALIAS = "json_annotated_field"


def _extract_unary_var(operand: Any) -> str | None:
    """Return the field name when operand is a bare JsonLogic var (query-builder is_empty / is_not_empty)."""
    if isinstance(operand, dict) and set(operand.keys()) == {"var"}:
        return operand["var"]
    if (
        isinstance(operand, list)
        and len(operand) == 1
        and isinstance(operand[0], dict)
        and set(operand[0].keys()) == {"var"}
    ):
        return operand[0]["var"]
    return None


def _resolve_lookup_field_name(field_name: str, field_prefix: str, index: int) -> tuple[str, int]:
    """Map a JsonLogic var to a Django lookup, annotating keys that contain `__`."""
    if "__" in field_name:
        return f"{JSON_ANNOTATED_FIELD_ALIAS}_{index}", index + 1
    return f"{field_prefix}{field_name}", index


def _annotate_json_key(queryset: QuerySet, field_name: str, json_field: str, index: int) -> tuple[QuerySet, int]:
    if "__" in field_name:
        queryset = queryset.annotate(**{f"{JSON_ANNOTATED_FIELD_ALIAS}_{index}": KeyTransform(field_name, json_field)})
        return queryset, index + 1
    return queryset, index


def _build_emptiness_query(field_name: str, field_prefix: str, index: int, is_empty: bool) -> tuple[Q, int]:
    """Match missing / JSON-null / empty-string values (query-builder is_empty / is_not_empty)."""
    lookup_field, index = _resolve_lookup_field_name(field_name, field_prefix, index)
    empty_q = Q(**{f"{lookup_field}__isnull": True}) | Q(**{lookup_field: ""})
    return (empty_q if is_empty else ~empty_q), index


# This is used to cast a json value from string into a float.
# Didn't find a simple way to do that.
# Using `__forcefloat` in a json field's lookup will cast as a double precision, e.g:
# `Instance.objects.filter(json__usable_vials_physical__forcefloat__gte= 1)`
# See:
# https://docs.djangoproject.com/en/4.2/howto/custom-lookups/
# https://medium.com/nerd-for-tech/custom-lookups-in-django-69fd13e35bdb

# Another alternative would have been to use an annotate in this way. But that complicate the filter flow because we
# would have to annotate every field we are casting for.
# Instance.objects.annotate(b=Cast(KeyTextTransform('usable_vials_physical', "json"), FloatField())).filter(b__gte=2)


class ExtractForceFloat(KeyTransformTextLookupMixin, Transform):
    lookup_name = "forcefloat"

    # KeyTransformTextLookupMixin
    # tell it to use ->> to extract the value as text otherwhise it can't be cast

    def as_sql(self, compiler, connection):
        sql, params = compiler.compile(self.lhs)
        sql = f"CAST({sql} AS DOUBLE PRECISION)"
        return sql, params


JSONField.register_lookup(ExtractForceFloat)


def extract_field_name(op: str, jsonlogic: dict[str, Any], params: Any) -> str:
    if len(params) != 2:
        raise ValueError(f"Unsupported JsonLogic. Operator {op} take exactly two operands: {jsonlogic}")

    if op not in EXTENDED_OPERATOR_LOOKUPS:
        raise ValueError(
            f"Unsupported JsonLogic (unknown operator {op}): {jsonlogic}. Supported operators: {list(EXTENDED_OPERATOR_LOOKUPS.keys())}"
        )

    field = params[0]
    if "var" not in field:
        if op == "in" and "var" in params[1]:
            return params[1]["var"]

        field_position = 1 if op == "in" else 0
        raise ValueError(
            f"Unsupported JsonLogic. Argument[{field_position}] must contain a variable for given "
            f"operator : {jsonlogic}"
        )
    return field["var"]


def annotate_suffixed_json_fields(
    queryset: QuerySet, jsonlogic: dict[str, Any], json_field: str, index: int = 1
) -> tuple[QuerySet, int]:
    """
    Keys in JSONField with `__` in their names cannot be used as is. We first have to annotate the key to a temporary
    field to reference that temporary field later.
    """
    if "!" in jsonlogic or "!!" in jsonlogic:
        inner = jsonlogic["!"] if "!" in jsonlogic else jsonlogic["!!"]
        var_name = _extract_unary_var(inner)
        if var_name is not None:
            return _annotate_json_key(queryset, var_name, json_field, index)
        return annotate_suffixed_json_fields(queryset, inner, json_field, index)

    if "and" in jsonlogic:
        for lookup in jsonlogic["and"]:
            queryset, index = annotate_suffixed_json_fields(queryset, lookup, json_field, index)
        return queryset, index
    if "or" in jsonlogic:
        for lookup in jsonlogic["or"]:
            queryset, index = annotate_suffixed_json_fields(queryset, lookup, json_field, index)
        return queryset, index

    if "some" in jsonlogic or "all" in jsonlogic or "none" in jsonlogic:
        operator = next(iter(jsonlogic.keys()))  # there's only 1 key
        form_var, jsonlogic = jsonlogic[operator]
        field_name = form_var["var"]
        if "__" in field_name:
            queryset = queryset.annotate(
                **{f"{JSON_ANNOTATED_FIELD_ALIAS}_{index}": KeyTransform(field_name, json_field)}
            )
            index = index + 1
        return annotate_suffixed_json_fields(queryset, jsonlogic, json_field, index)

    op = next(iter(jsonlogic.keys()))
    params = jsonlogic[op]
    field_name = extract_field_name(op, jsonlogic, params)
    if "__" in field_name:
        queryset = queryset.annotate(**{f"{JSON_ANNOTATED_FIELD_ALIAS}_{index}": KeyTransform(field_name, json_field)})
        return queryset, index + 1
    return queryset, index


def jsonlogic_to_q(
    jsonlogic: dict[str, Any],
    field_prefix: str = "",
    index: int = 1,
    recursion_func: Callable | None = None,
) -> tuple[Q, int]:
    """Converts a JsonLogic query to a Django Q object.

    :param jsonlogic: The JsonLogic query to convert, stored in a Python dict. Example: {"and": [{"==": [{"var": "gender"}, "F"]}, {"<": [{"var": "age"}, 25]}]}
    :param field_prefix: A prefix to add to all fields in the generated query. Useful to follow a relationship or to dig in a JSONField
    :param index: an index of fields with double underscores replaced
    :param recursion_func: Optionally specify a function to call for recursion, allowing this method to be "wrapped". By default, when no function is specified, it calls itself.

    :return: A Django Q object.
    """

    func = jsonlogic_to_q if recursion_func is None else recursion_func

    if "and" in jsonlogic:
        sub_query = Q()
        for lookup in jsonlogic["and"]:
            query, index = func(lookup, field_prefix, index)
            sub_query = operator.and_(sub_query, query)
        return sub_query, index
    if "or" in jsonlogic:
        sub_query = Q()
        for lookup in jsonlogic["or"]:
            query, index = func(lookup, field_prefix, index)
            sub_query = operator.or_(sub_query, query)
        return sub_query, index
    if "!" in jsonlogic:
        inner = jsonlogic["!"]
        var_name = _extract_unary_var(inner)
        if var_name is not None:
            return _build_emptiness_query(var_name, field_prefix, index, is_empty=True)
        query, index = func(inner, field_prefix, index)
        return ~query, index
    if "!!" in jsonlogic:
        inner = jsonlogic["!!"]
        var_name = _extract_unary_var(inner)
        if var_name is not None:
            return _build_emptiness_query(var_name, field_prefix, index, is_empty=False)
        raise ValueError(f"Unsupported JsonLogic for '!!': {jsonlogic}")

    if not jsonlogic.keys():
        return Q(), index

    # Binary operators
    op = next(iter(jsonlogic.keys()))
    params = jsonlogic[op]
    field_name = extract_field_name(op, jsonlogic, params)
    if "__" in field_name:
        field_name = f"{JSON_ANNOTATED_FIELD_ALIAS}_{index}"
        index = index + 1
    else:
        field_name = f"{field_prefix}{field_name}"
    value = params[0] if op == "in" else params[1]

    extract = ""
    if isinstance(value, (int, float)) and field_prefix:
        # Since inside the json everything is cast as string we cast back as int
        extract = "__forcefloat"

    if isinstance(value, str):
        value = value.strip()

    lookup = EXTENDED_OPERATOR_LOOKUPS[op]

    f = f"{field_name}{extract}__{lookup}"
    q = Q(**{f: value})

    if op == "!=":
        # invert the filter
        q = ~q
    return q, index


def instance_jsonlogic_to_q(
    jsonlogic: dict[str, Any],
    field_prefix: str = "",
    index: int = 1,
    recursion_func: Callable | None = None,
) -> tuple[Q, int]:
    """Converts a JsonLogic query to a Django Q object for filtering Instance objects.

    This function extends the basic jsonlogic_to_q() with support for array field operations
    like "some" and "all" that work with space-separated string fields in JSON data.

    JsonLogic is a standardized way to express complex queries as JSON objects.
    See https://jsonlogic.com/ for the specification.

    Args:
        jsonlogic: The JsonLogic query as a Python dict
        field_prefix: Prefix to add to all field names (e.g., "json__" for JSONField lookups)
        index: An index of fields with double underscores replaced
        recursion_func: Function to use for recursion (defaults to self)

    Returns:
        Django Q object that can be used in queryset filters

    Examples:
        # Basic comparison operators
        filters = {"==": [{"var": "gender"}, "F"]}
        q = instance_jsonlogic_to_q(filters, field_prefix="json__")
        # Result: Q(json__gender__exact="F")

        # Logical operators (AND/OR/NOT)
        filters = {
            "and": [
                {"==": [{"var": "gender"}, "F"]},
                {"<": [{"var": "age"}, 25]}
            ]
        }
        q = instance_jsonlogic_to_q(filters, field_prefix="json__")
        # Result: Q(json__gender__exact="F") & Q(json__age__lt=25)

        # Array field operations with space-separated strings
        # "some": field contains ALL specified values
        filters = {
            "some": [
                {"var": "colors"},  # field name
                {"in": [{"var": ""}, ["red", "blue"]]}  # condition
            ]
        }
        q = instance_jsonlogic_to_q(filters, field_prefix="json__")
        # Result: Q(json__colors__icontains="red") & Q(json__colors__icontains="blue")

        # "all": field contains EXACTLY the specified values (no extras)
        filters = {
            "all": [
                {"var": "colors"},
                {"in": [{"var": ""}, ["red", "blue"]]}
            ]
        }
        q = instance_jsonlogic_to_q(filters, field_prefix="json__")
        # Result: Q(json__colors__regex="^blue red$")  # sorted pattern

        # "in" operator for field in array or string containment
        filters = {"in": [{"var": "status"}, ["active", "pending"]]}
        q = instance_jsonlogic_to_q(filters, field_prefix="json__")
        # Result: Q(json__status__in=["active", "pending"])

        # Query-builder "like" (contains): needle first
        filters = {"in": ["Beau", {"var": "name"}]}
        q = instance_jsonlogic_to_q(filters, field_prefix="json__")
        # Result: Q(json__name__icontains="Beau")

        # Query-builder "is_empty" / "is_not_empty"
        filters = {"!": {"var": "name"}}
        q = instance_jsonlogic_to_q(filters, field_prefix="json__")
        # Result: Q(json__name__isnull=True) | Q(json__name="")

    Supported Operators:
        - Comparison: ==, !=, >, >=, <, <=
        - Logical: and, or, ! (not), !! (truthy / is_not_empty)
        - Array: in (field-first or needle-first), some, all
        - Field prefix handling for JSONField lookups
        - Automatic type casting for numeric values in JSON fields
    """

    recursion_function = instance_jsonlogic_to_q if recursion_func is None else recursion_func

    # Handle logical group operators (AND/OR/NOT) and query-builder emptiness checks
    if "and" in jsonlogic:
        return _handle_and_operator(jsonlogic["and"], field_prefix, index, recursion_function)
    if "or" in jsonlogic:
        return _handle_or_operator(jsonlogic["or"], field_prefix, index, recursion_function)
    if "!" in jsonlogic:
        inner = jsonlogic["!"]
        var_name = _extract_unary_var(inner)
        if var_name is not None:
            return _build_emptiness_query(var_name, field_prefix, index, is_empty=True)
        query, index = recursion_function(inner, field_prefix, index)
        return ~query, index
    if "!!" in jsonlogic:
        inner = jsonlogic["!!"]
        var_name = _extract_unary_var(inner)
        if var_name is not None:
            return _build_emptiness_query(var_name, field_prefix, index, is_empty=False)
        raise ValueError(f"Unsupported JsonLogic for '!!': {jsonlogic}")

    # Handle array field operations (some/all)
    if "some" in jsonlogic or "all" in jsonlogic:
        return _handle_array_operators(jsonlogic, field_prefix, index, recursion_function)

    # Handle binary comparison operators
    return _handle_binary_operators(jsonlogic, field_prefix, index)


def _handle_and_operator(
    conditions: list, field_prefix: str, index: int, recursion_function: Callable
) -> tuple[Q, int]:
    """Handle AND operator by combining all conditions with logical AND."""
    sub_query = Q()
    for condition in conditions:
        query, index = recursion_function(condition, field_prefix, index)
        sub_query = operator.and_(sub_query, query)
    return sub_query, index


def _handle_or_operator(conditions: list, field_prefix: str, index: int, recursion_function: Callable) -> tuple[Q, int]:
    """Handle OR operator by combining all conditions with logical OR."""
    sub_query = Q()
    for condition in conditions:
        query, index = recursion_function(condition, field_prefix, index)
        sub_query = operator.or_(sub_query, query)
    return sub_query, index


def _handle_array_operators(
    jsonlogic: dict[str, Any], field_prefix: str, index: int, recursion_function: Callable
) -> tuple[Q, int]:
    """Handle 'some' and 'all' operators for array-like string fields.

    These operators work with space-separated string fields stored in JSON data.
    For example, if a field contains "red blue green", it can be queried with
    array operators to check for specific value combinations.

    Args:
        jsonlogic: JsonLogic dict containing 'some' or 'all' operator
        field_prefix: Field prefix for JSONField lookups
        recursion_function: Recursion function

    Returns:
        Django Q object for the array operation

    Raises:
        ValueError: If the JsonLogic structure is not supported
    """
    operator_key = "some" if "some" in jsonlogic else "all"
    var, condition = jsonlogic[operator_key]
    field = var["var"]

    # Only support: { "in": [ { "var": "" }, [array] ] }
    if "in" not in condition:
        raise ValueError(f"Unsupported JsonLogic for '{operator_key}': {jsonlogic}")

    in_params = condition["in"]
    if not (
        isinstance(in_params, list)
        and len(in_params) == 2
        and isinstance(in_params[0], dict)
        and in_params[0].get("var") == ""
    ):
        raise ValueError(f"Unsupported JsonLogic for '{operator_key}': {jsonlogic}")

    value_list = in_params[1]

    if operator_key == "some":
        # "some": field must contain ALL specified values
        # Example: field="red blue" matches ["red", "blue"] but not ["red", "yellow"]
        return _build_some_query(field, value_list, field_prefix, index)

    if operator_key == "all":
        # "all": field must contain EXACTLY the specified values (no extras)
        # Example: field="red blue" matches ["red", "blue"] but not ["red", "blue", "green"]
        return _build_all_query(field, value_list, field_prefix, index)

    raise ValueError(f"Unsupported JsonLogic for '{operator_key}': {jsonlogic}")


def _build_some_query(field: str, value_list: list, field_prefix: str, index: int) -> tuple[Q, int]:
    """Build query for 'some' operator: field must contain all specified values."""
    q = Q()
    for value in value_list:
        if "__" in field:
            field_name = f"{JSON_ANNOTATED_FIELD_ALIAS}_{index}"
            index = index + 1
        else:
            field_name = f"{field_prefix}{field}"
        q = q & Q(**{f"{field_name}__icontains": value})
    return q, index


def _build_all_query(field: str, value_list: list, field_prefix: str, index: int) -> tuple[Q, int]:
    """Build query for 'all' operator: field must contain exactly the specified values.

    Uses regex pattern matching to ensure the field contains only the specified values
    in any order, with no extra values.
    """
    # Sort the value list for consistent comparison
    sorted_values = sorted(value_list)
    # Create a pattern that matches the sorted string representation
    pattern = r"^" + r" ".join(re.escape(v) for v in sorted_values) + r"$"
    if "__" in field:
        field_name = f"{JSON_ANNOTATED_FIELD_ALIAS}_{index}"
        index = index + 1
    else:
        field_name = f"{field_prefix}{field}"
    return Q(**{f"{field_name}__regex": pattern}), index


def _handle_binary_operators(jsonlogic: dict[str, Any], field_prefix: str, index: int) -> tuple[Q, int]:
    """Handle binary comparison operators (==, !=, >, >=, <, <=, in).

    Args:
        jsonlogic: JsonLogic dict containing a single binary operator
        field_prefix: Field prefix for JSONField lookups

    Returns:
        Django Q object for the binary operation

    Raises:
        ValueError: If the JsonLogic structure is not supported
    """
    if not jsonlogic.keys():
        return Q(), index

    op = next(iter(jsonlogic.keys()))
    params = jsonlogic[op]

    if len(params) != 2:
        raise ValueError(f"Unsupported JsonLogic. Operator {op} takes exactly two operands: {jsonlogic}")

    # Handle "in" operator specially (field in array vs string containment)
    if op == "in":
        return _handle_in_operator(params, field_prefix, index)

    # Handle standard comparison operators
    return _handle_comparison_operators(op, params, field_prefix, index)


def _handle_in_operator(params: list, field_prefix: str, index: int) -> tuple[Q, int]:
    """Handle 'in' operator for field in array or string containment.

    Supports:
    1. field in array: {"in": [{"var": "status"}, ["active", "pending"]]}
    2. string containment (field first): {"in": [{"var": "name"}, "john"]}
    3. substring / query-builder `like` (needle first): {"in": ["Beau", {"var": "name"}]}
    """
    left, right = params[0], params[1]

    # Query-builder `like`: {"in": [needle, {"var": "field"}]}
    if isinstance(left, str) and isinstance(right, dict) and "var" in right:
        field_name, index = _resolve_lookup_field_name(right["var"], field_prefix, index)
        return Q(**{f"{field_name}__icontains": left.strip()}), index

    if not isinstance(left, dict) or "var" not in left:
        raise ValueError("Unsupported 'in' usage: field must be a variable")

    field_name, index = _resolve_lookup_field_name(left["var"], field_prefix, index)

    if isinstance(right, list):
        # Field in array: {"in": [{"var": "status"}, ["active", "pending"]]}
        return Q(**{f"{field_name}__in": right}), index

    if isinstance(right, str):
        # String containment: {"in": [{"var": "name"}, "john"]}
        return Q(**{f"{field_name}__icontains": right.strip()}), index

    raise ValueError(f"Unsupported 'in' usage: {params}")


def _handle_comparison_operators(op: str, params: list, field_prefix: str, index: int) -> tuple[Q, int]:
    """Handle standard comparison operators (==, !=, >, >=, <, <=)."""
    if op not in COMPARISON_OPERATOR_LOOKUPS:
        raise ValueError(
            f"Unsupported JsonLogic (unknown operator {op}): {params}. "
            f"Supported operators: {[*list(COMPARISON_OPERATOR_LOOKUPS.keys()), 'in', 'some', 'all']}"
        )

    field = params[0]
    value = params[1]

    if "var" not in field:
        raise ValueError(f"Unsupported JsonLogic. First argument must contain a variable: {params}")

    field_name = field["var"]

    # Handle numeric type casting for JSON fields
    extract = ""
    if isinstance(value, (int, float)) and field_prefix:
        # Since JSON fields store everything as strings, we need to cast back to numeric
        extract = "__forcefloat"

    lookup = COMPARISON_OPERATOR_LOOKUPS[op]
    field_name = field["var"]
    if "__" in field_name:
        field_name = f"{JSON_ANNOTATED_FIELD_ALIAS}_{index}"
        index = index + 1
    else:
        field_name = f"{field_prefix}{field_name}"
    field_lookup = f"{field_name}{extract}__{lookup}"
    q = Q(**{field_lookup: value})

    # Handle negation for != operator
    if op == "!=":
        q = ~q

    return q, index


def jsonlogic_to_exists_q_clauses(
    jsonlogic: dict[str, Any], queryset: Any, id_field_name: str, group_by_field_name: str
) -> Q:
    """Converts a JsonLogic query to a Django Q object for use in Exists clauses.
    This is used to filter entities based on the existence of certain conditions
    in their related instances.
    :param jsonlogic: The JsonLogic query to convert, stored in a Python dict.
    Example:
     "or":[
        {">=":[{"var":"23"},900]},
        {"==":[{"var":"22"},700]},
        {"and":[
            {"<=":[{"var":"23"},1500]},
            {"==":[{"var":"24"},1000]}
        ]}
    ]
    :param entities: The Django model manager for the entities to filter. Should be a QuerySet or Manager.
    :param id_field_name: The name of the field in the entities that corresponds to the "var" in the JsonLogic query.
    :param group_by_field_name: The name of the field used to group the entities in the Exists clause.
    :return: A Django Q object.
    """
    if "and" in jsonlogic:
        sub_query = Q()
        for lookup in jsonlogic["and"]:
            sub_query = operator.and_(
                sub_query,
                jsonlogic_to_exists_q_clauses(lookup, queryset, id_field_name, group_by_field_name),
            )
        return sub_query
    if "or" in jsonlogic:
        sub_query = Q()
        for lookup in jsonlogic["or"]:
            sub_query = operator.or_(
                sub_query,
                jsonlogic_to_exists_q_clauses(lookup, queryset, id_field_name, group_by_field_name),
            )
        return sub_query
    if "!" in jsonlogic:
        return ~jsonlogic_to_exists_q_clauses(jsonlogic["!"], queryset, id_field_name, group_by_field_name)

    if not jsonlogic.keys():
        return Q()

    op = next(iter(jsonlogic.keys()))
    params = jsonlogic[op]

    field_position = 1 if op == "in" else 0
    field = params[field_position]
    value = params[0] if op == "in" else params[1]
    # This break flexibility, maybe we can two parameters "value_field_name" and "string_value_field_name"
    value_field_name = "string_value" if isinstance(value, str) else "value"
    q = Q(
        Exists(
            queryset.filter(
                **{
                    group_by_field_name: OuterRef(group_by_field_name),
                    id_field_name: field["var"],
                }
            ).filter(Q(**{f"{value_field_name}__{EXTENDED_OPERATOR_LOOKUPS[op]}": value}))
        )
    )

    if op == "!=":
        # invert the filter
        q = ~q
    return q


def _is_or_of_some(jsonlogic: dict[str, Any]) -> bool:
    branches = jsonlogic.get("or")
    return bool(branches) and all("some" in branch for branch in branches)


def _any_instance_matches(some_blocks: list[dict[str, Any]], field_prefix: str, index: int) -> tuple[Exists, int]:
    """Match the entities with an instance that satisfies at least one of the `some` blocks.

    Postgres can turn a single EXISTS into a join and start from the matching instances. It can't do that with
    several EXISTS combined with OR: it then checks each of them for every entity, which is very slow on large
    accounts.
    """
    from iaso.models import Form, Instance

    # We look up the form ids first because Postgres can't use the indexes on iaso_instance when the OR also
    # reads a column of iaso_form. Several forms can share a form_id, and deleted forms still have instances.
    form_names = {block["some"][0]["var"] for block in some_blocks}
    form_pks = defaultdict(list)
    for pk, name in Form.objects_include_deleted.filter(form_id__in=form_names).values_list("pk", "form_id"):
        form_pks[name].append(pk)

    queryset = Instance.non_deleted_objects.filter(entity_id=OuterRef("id"))
    any_block = Q()
    for block in some_blocks:
        form_var, conditions = block["some"]
        queryset, _ = annotate_suffixed_json_fields(queryset, conditions, "json", index)
        q, index = entities_jsonlogic_to_q(conditions, field_prefix, index)
        any_block |= Q(form_id__in=form_pks[form_var["var"]]) & q

    return Exists(queryset.filter(any_block)), index


def entities_jsonlogic_to_q(
    jsonlogic: dict[str, Any],
    field_prefix: str = "",
    index: int = 1,
) -> tuple[None | Exists | Q | NegatedExpression, int]:
    """This enhances the jsonlogic_to_q() method to allow filtering entities on
    the submitted values of their instances.
    It also converts a JsonLogic query to a Django Q object.

    :param jsonlogic: The JsonLogic query to convert, stored in a Python dict. Example:
    {
        "and": [
            {
                "some": [
                    { "var": "form_1_id" },
                    {
                        "and": [
                            { "==": [{"var": "gender"}, "female"] },
                            { "==": [{"var": "serie_id"}, "2"] }
                        ]
                    }
                ]
            },
            {
                "some": [
                    { "var": "form_2_id" },
                    { "==": [{"var": "result"}, "negative"] }
                ]
            }
        ]
    }

    :return: A Django Q object.
    """
    from iaso.models import Instance

    if "some" in jsonlogic or "all" in jsonlogic or "none" in jsonlogic:
        operator = next(iter(jsonlogic.keys()))  # there's only 1 key
        form_var, conditions = jsonlogic[operator]
        form_id = form_var["var"]

        form_id_filter = Q(entity_id=OuterRef("id")) & Q(form__form_id=form_id)

        if operator == "some":
            queryset, _ = annotate_suffixed_json_fields(Instance.non_deleted_objects, conditions, "json", index)
            q, index = entities_jsonlogic_to_q(conditions, field_prefix, index)
            return Exists(queryset.filter(form_id_filter & q)), index
        if operator == "all":
            # In case of "all", we do a double filter:
            # - EXIST on the form without conditions to exclude entities that don't have the form
            # - NOT EXIST on the form with inverted conditions, so only get forms that only have
            #   the desired conditions
            queryset, _ = annotate_suffixed_json_fields(Instance.non_deleted_objects, conditions, "json", index)
            q, index = entities_jsonlogic_to_q(conditions, field_prefix, index)
            return Exists(queryset.filter(form_id_filter)) & ~Exists(queryset.filter(form_id_filter & ~q)), index
        # if operator == "none":
        queryset, _ = annotate_suffixed_json_fields(Instance.non_deleted_objects, conditions, "json", index)
        q, index = entities_jsonlogic_to_q(conditions, field_prefix, index)
        return ~Exists(queryset.filter(form_id_filter & q)), index

    if _is_or_of_some(jsonlogic):
        return _any_instance_matches(jsonlogic["or"], field_prefix, index)

    return jsonlogic_to_q(
        jsonlogic,
        field_prefix="json__",
        index=index,
        recursion_func=entities_jsonlogic_to_q,
    )


def matches_all(field_value, expected_list):
    return sorted(field_value.split()) == sorted(expected_list)


def jsonlogic_variable_names(jsonlogic: Any) -> Iterator[str]:
    """Yield the variable names a JsonLogic expression reads, at any depth, in order of appearance (duplicates kept).

    A variable is `{"var": "age"}` or, with a default value, `{"var": ["age", 0]}`; an empty name (`{"var": ""}`,
    the whole data) is skipped.

    >>> list(jsonlogic_variable_names({"and": [{">": [{"var": "age"}, 60]}, {"==": [{"var": ["gender", ""]}, "F"]}]}))
    ['age', 'gender']
    """
    if isinstance(jsonlogic, dict):
        for operator_name, operand in jsonlogic.items():
            if operator_name == "var":
                name = operand[0] if isinstance(operand, list) and operand else operand
                if isinstance(name, str) and name:
                    yield name
            else:
                yield from jsonlogic_variable_names(operand)
    elif isinstance(jsonlogic, list):
        for item in jsonlogic:
            yield from jsonlogic_variable_names(item)
