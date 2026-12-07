"""
Those models define a static definition of a workflow. (See it as a hardcoded graph template).

Each workflow is made of multiple nodes or tasks.
"""

from autoslug import AutoSlugField
from django.contrib.auth import get_user_model
from django.db import IntegrityError, models, transaction
from django.db.models import Q

from iaso.models import Instance
from iaso.models.base import UserRole
from iaso.models.common import BulkAutoSlugField, CreatedAndUpdatedModel
from iaso.utils.models.soft_deletable import (
    DefaultSoftDeletableManager,
    IncludeDeletedSoftDeletableManager,
    OnlyDeletedSoftDeletableManager,
    SoftDeletableModel,
)


class PositionChoices(models.TextChoices):
    last = "last", "Last"
    first = "first", "First"
    child_of = "child_of", "Child Of"


class ValidationWorkflow(CreatedAndUpdatedModel, SoftDeletableModel):
    """
    Static definition of a workflow
    """

    name = models.CharField(max_length=256)
    slug = AutoSlugField(populate_from="name", unique=True, unique_with="account_id")

    account = models.ForeignKey("Account", on_delete=models.CASCADE)

    description = models.TextField(blank=True, max_length=1024)

    created_by = models.ForeignKey(
        get_user_model(), null=True, blank=True, on_delete=models.SET_NULL, related_name="%(class)s_created_set"
    )
    updated_by = models.ForeignKey(
        get_user_model(), null=True, blank=True, on_delete=models.SET_NULL, related_name="%(class)s_updated_set"
    )

    objects = DefaultSoftDeletableManager()
    objects_include_deleted = IncludeDeletedSoftDeletableManager()
    objects_only_deleted = OnlyDeletedSoftDeletableManager()

    def __str__(self):
        return self.name

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["account", "slug"],
                condition=Q(deleted_at__isnull=True),
                name="unique_account_slug_if_not_deleted",
            ),
            models.UniqueConstraint(
                fields=["account", "name"],
                condition=Q(deleted_at__isnull=True),
                name="unique_account_name_if_not_deleted",
            ),
        ]

    def is_artifact_allowed(self, instance):
        if self.form_set.count():
            return isinstance(instance, Instance) and self.form_set.filter(pk=instance.form_id).exists()
        # by default we don't allow it if no forms has been configured.
        return False

    def get_starting_node(self):
        return self.node_templates.get(previous_node_templates__isnull=True)

    @transaction.atomic
    def delete_node_template(self, node):
        previous_nodes = list(node.previous_node_templates.values_list("pk", flat=True))
        next_nodes_can_skip = dict(node.next_node_templates.values_list("pk", "can_skip_previous_nodes"))
        next_nodes = list(next_nodes_can_skip)

        through_table = node.next_node_templates.through

        # we update the previous nodes by linking them to deleted node next nodes
        through_table.objects.bulk_create(
            [
                through_table(
                    from_validationnodetemplate_id=prev,
                    to_validationnodetemplate_id=nxt,
                )
                for (prev, nxt) in zip(previous_nodes, next_nodes, strict=False)
            ],
            ignore_conflicts=True,
            batch_size=100,
        )

        q_delete = Q()
        for prev in previous_nodes:
            q_delete |= Q(from_validationnodetemplate_id=prev, to_validationnodetemplate_id=node.id)
        for nxt in next_nodes:
            q_delete |= Q(from_validationnodetemplate_id=node.id, to_validationnodetemplate_id=nxt)

        if q_delete:
            through_table.objects.filter(q_delete).delete()

        node.delete()

        # Only the deletion of the starting step makes its next steps the new starting steps
        nodes_to_reset = [pk for pk, can_skip in next_nodes_can_skip.items() if can_skip]
        if not previous_nodes and nodes_to_reset:
            ValidationNodeTemplate.objects.filter(pk__in=nodes_to_reset, previous_node_templates__isnull=True).update(
                can_skip_previous_nodes=False
            )

    @transaction.atomic
    def insert_node_template(self, node, position=PositionChoices.last, parent_node_templates=None):
        """
        Function to insert a node in the workflow
        """

        # Only the inserted step can become a starting step: in first position, or in last position of an empty workflow
        is_starting_node = False

        if position == PositionChoices.last:
            last_nodes = list(self.node_templates.filter(next_node_templates__isnull=True).exclude(pk=node.pk))
            node.previous_node_templates.set(last_nodes)
            is_starting_node = not last_nodes

        if position == PositionChoices.first:
            node.next_node_templates.set(
                self.node_templates.filter(previous_node_templates__isnull=True).exclude(pk=node.pk)
            )
            is_starting_node = True

        if position == PositionChoices.child_of:
            if not parent_node_templates:
                raise ValueError("parent_nodes is required")

            previous_nodes = [x.pk for x in parent_node_templates]

            next_nodes = list(
                ValidationNodeTemplate.objects.filter(previous_node_templates__pk__in=previous_nodes)
                .values_list("pk", flat=True)
                .distinct("pk")
            )

            # future previous nodes should be updated and get their next nodes removed
            through_table = node.next_node_templates.through

            to_delete = Q()
            for prev in previous_nodes:
                for nxt in next_nodes:
                    to_delete |= Q(
                        from_validationnodetemplate_id=prev,
                        to_validationnodetemplate_id=nxt,
                    )
            if to_delete:
                through_table.objects.filter(to_delete).delete()

            # update the related previous nodes to point to the current inserted node and update the next nodes so their previous node is current inserted node
            through_table.objects.bulk_create(
                [
                    through_table(
                        from_validationnodetemplate_id=prev,
                        to_validationnodetemplate_id=node.id,
                    )
                    for prev in previous_nodes
                ]
                + [
                    through_table(from_validationnodetemplate_id=node.id, to_validationnodetemplate_id=nxt)
                    for nxt in next_nodes
                ],
                ignore_conflicts=True,
            )

        if is_starting_node and node.can_skip_previous_nodes:
            node.can_skip_previous_nodes = False
            node.save(update_fields=["can_skip_previous_nodes"])

    @transaction.atomic
    def move_node_template(self, node, position=None, parent_node_templates=None):
        if not position:
            raise ValueError("Position is required")

        if position == PositionChoices.last and not node.next_node_templates.exists():
            # nothing to do , node is already last
            return

        if position == PositionChoices.first and not node.previous_node_templates.exists():
            # nothing to do , node is already first
            return

        if position == PositionChoices.child_of and not parent_node_templates:
            raise ValueError("parent_nodes is required")

        new_previous_nodes = []
        new_next_nodes = []

        if position == PositionChoices.first:
            new_next_nodes = list(
                set(self.node_templates.filter(previous_node_templates__isnull=True).values_list("pk", flat=True))
            )

        if position == PositionChoices.last:
            new_previous_nodes = list(
                set(self.node_templates.filter(next_node_templates__isnull=True).values_list("pk", flat=True))
            )

        if position == PositionChoices.child_of:
            new_next_nodes = list(
                ValidationNodeTemplate.objects.filter(previous_node_templates__in=parent_node_templates)
                .values_list("pk", flat=True)
                .distinct()
            )
            new_previous_nodes = [x.pk for x in parent_node_templates]

        old_previous = list(node.previous_node_templates.values_list("pk", flat=True))
        old_next_can_skip = dict(node.next_node_templates.values_list("pk", "can_skip_previous_nodes"))
        old_next = list(old_next_can_skip)

        through_table = node.next_node_templates.through

        q_delete = Q()

        for prev in old_previous:
            q_delete |= Q(from_validationnodetemplate_id=prev, to_validationnodetemplate_id=node.id)

        for prev in new_previous_nodes:
            for new_nxt in new_next_nodes:
                q_delete |= Q(from_validationnodetemplate_id=prev, to_validationnodetemplate_id=new_nxt)

        if q_delete:
            through_table.objects.filter(q_delete).delete()

        node.next_node_templates.clear()

        through_table.objects.bulk_create(
            [
                through_table(from_validationnodetemplate_id=prev, to_validationnodetemplate_id=nxt)
                for (prev, nxt) in zip(old_previous, old_next, strict=False)
            ]
            + [
                through_table(from_validationnodetemplate_id=prev, to_validationnodetemplate_id=node.id)
                for prev in new_previous_nodes
            ]
            + [
                through_table(from_validationnodetemplate_id=node.id, to_validationnodetemplate_id=nxt)
                for nxt in new_next_nodes
            ],
            ignore_conflicts=True,
        )

        # A starting step has no previous step to skip: reset the steps that became starting steps
        is_moved_to_first = not new_previous_nodes
        was_first = not old_previous

        nodes_to_reset = []
        if is_moved_to_first and node.can_skip_previous_nodes:
            nodes_to_reset.append(node.pk)
        if was_first:
            # its next steps are now the starting steps
            nodes_to_reset += [pk for pk, can_skip in old_next_can_skip.items() if can_skip]

        if nodes_to_reset:
            ValidationNodeTemplate.objects.filter(
                pk__in=nodes_to_reset,
                previous_node_templates__isnull=True,
            ).update(can_skip_previous_nodes=False)

    DUPLICATE_MAX_ATTEMPTS = 5
    # Length of the longest copy suffix we support, " (copy 99999999999)"
    DUPLICATE_MAX_SUFFIX_LENGTH = 20
    # Fields not copied from the original: regenerated (id, name, slug, timestamps) or reset for the copy
    DUPLICATE_EXCLUDED_FIELDS = {
        "id",
        "name",
        "slug",
        "created_by",
        "updated_by",
        "created_at",
        "updated_at",
        "deleted_at",
    }

    def get_duplicate_name(self):
        """
        First free name among "<name> (copy)", "<name> (copy 2)", ... in the account.
        The existing copies are fetched in a single query, the free name is then picked in Python.
        Soft deleted copies keep their name: a restored workflow must not clash with a newer copy.
        """
        max_length = self._meta.get_field("name").max_length

        def candidate(index):
            suffix = " (copy)" if index == 1 else f" (copy {index})"
            return f"{self.name[: max_length - len(suffix)]}{suffix}"

        # The name is truncated to fit the suffix, more as the suffix grows ("(copy)", "(copy 2)", "(copy 100)"),
        # so match on a prefix that every copy keeps whatever its suffix. The regex then keeps only names
        # ending in "(copy)" or "(copy N)". This is a superset: the exact match is done in Python below.
        taken = set(
            ValidationWorkflow.objects_include_deleted.filter(
                account_id=self.account_id,
                name__startswith=self.name[: max_length - self.DUPLICATE_MAX_SUFFIX_LENGTH],
                name__regex=r" \(copy( [0-9]+)?\)$",
            ).values_list("name", flat=True)
        )
        index = 1
        while candidate(index) in taken:
            index += 1
        return candidate(index)

    def _create_duplicate_workflow(self, user):
        """
        Two users duplicating the same workflow at the same time may compute the same name (or slug):
        the second insert then violates a unique constraint, so we retry with a freshly computed name.
        """
        # Every column is copied (foreign keys included, through their "<name>_id"), except the excluded ones,
        # so a field added later is copied by default. Many-to-many and reverse relations are not columns,
        # they are handled by duplicate().
        copied_fields = {
            field.attname: getattr(self, field.attname)
            for field in self._meta.concrete_fields
            if field.name not in self.DUPLICATE_EXCLUDED_FIELDS
        }

        def create():
            with transaction.atomic():  # savepoint, so the outer transaction survives a failed insert
                return ValidationWorkflow.objects.create(
                    **copied_fields, name=self.get_duplicate_name(), created_by=user
                )

        for _ in range(self.DUPLICATE_MAX_ATTEMPTS - 1):
            try:
                return create()
            except IntegrityError:
                continue
        # Last attempt: a remaining conflict is raised to the caller
        return create()

    @transaction.atomic
    def duplicate(self, user):
        """
        Copy of the workflow with its steps, their required roles and their order.
        Linked forms are not copied (a form belongs to a single workflow), so the copy has no processes.
        Callers should prefetch "node_templates" with their "roles_required" and "next_node_templates".
        """
        copy = self._create_duplicate_workflow(user)

        nodes = list(self.node_templates.all())
        new_nodes = ValidationNodeTemplate.objects.bulk_create(
            [
                ValidationNodeTemplate(
                    workflow=copy,
                    name=node.name,
                    # Already unique within the original workflow, so also within the (empty) copy
                    slug=node.slug,
                    description=node.description,
                    can_skip_previous_nodes=node.can_skip_previous_nodes,
                )
                for node in nodes
            ]
        )
        new_node_id_by_old_id = {node.id: new_node.id for node, new_node in zip(nodes, new_nodes, strict=False)}

        roles_through = ValidationNodeTemplate.roles_required.through
        roles_through.objects.bulk_create(
            [
                roles_through(validationnodetemplate_id=new_node_id_by_old_id[node.id], userrole_id=role.id)
                for node in nodes
                for role in node.roles_required.all()
            ]
        )

        next_through = ValidationNodeTemplate.next_node_templates.through
        next_through.objects.bulk_create(
            [
                next_through(
                    from_validationnodetemplate_id=new_node_id_by_old_id[node.id],
                    to_validationnodetemplate_id=new_node_id_by_old_id[next_node.id],
                )
                for node in nodes
                for next_node in node.next_node_templates.all()
            ]
        )
        return copy

    def dump_nodes(self):
        if "node_templates" in getattr(self, "_prefetched_objects_cache", {}):
            node_templates = self._prefetched_objects_cache["node_templates"]
        else:
            node_templates = self.node_templates.all().order_by("id")

        flatten_graph = {x.pk: getattr(x, "prefetched_next_nodes", x.next_node_templates.all()) for x in node_templates}

        if "node_templates" in getattr(self, "_prefetched_objects_cache", {}):
            start = next(x for x in self._prefetched_objects_cache["node_templates"] if not x.has_previous)
        else:
            start = self.get_starting_node()

        def walk(node, visited):
            path = []
            current = node

            while True:
                if current.pk in visited:
                    path.append(f"[cycle:{current.slug}]")
                    return path

                visited.add(current.pk)
                path.append(current.slug)

                next_nodes = flatten_graph[current.pk]

                if not next_nodes:
                    # end node there
                    return path

                if len(next_nodes) > 1:
                    # split in branches
                    branches = [walk(next_node, visited.copy()) for next_node in next_nodes]
                    path.append(branches)
                    return path

                current = next_nodes[0]

        return walk(start, set())


class ValidationNodeTemplate(CreatedAndUpdatedModel):
    """
    Static definition of a node in the workflow (aka a Task) to do in order to continue the validation.
    """

    workflow = models.ForeignKey(ValidationWorkflow, on_delete=models.CASCADE, related_name="node_templates")
    name = models.CharField(max_length=256)
    slug = BulkAutoSlugField(populate_from="name", unique=True, unique_with="workflow_id")
    description = models.CharField(max_length=1024, blank=True)
    next_node_templates = models.ManyToManyField(
        "self", symmetrical=False, related_name="previous_node_templates", blank=True
    )
    roles_required = models.ManyToManyField(UserRole, blank=True)
    can_skip_previous_nodes = models.BooleanField(default=False)

    class Meta:
        unique_together = [("workflow", "name"), ("workflow", "slug")]

    def __str__(self):
        return self.name

    def get_validation_nodes(self):
        return self.validationnode_set.all()

    def is_final_node(self):
        return not self.next_node_templates.count()

    def get_all_previous_nodes_with_validation_status(self, instance):
        visited = set()
        stack = list(
            self.previous_node_templates.prefetch_related("validationnode_set").filter(
                validationnode__instance=instance
            )
        )
        while stack:
            node = stack.pop()
            if node.pk not in visited:
                visited.add(node.pk)
                stack.extend(node.get_all_previous_nodes_with_validation_status(instance))

        return ValidationNodeTemplate.objects.filter(pk__in=visited)

    def get_all_previous_nodes_for_bypass(self, instance):
        from iaso.models.validation_workflow.validation_node import ValidationNodeStatus

        visited = set()
        stack = list(
            self.previous_node_templates.prefetch_related("validationnode_set")
            .filter(validationnode__status_in=[ValidationNodeStatus.REJECTED, ValidationNodeStatus.UNKNOWN])
            .filter(validationnode__instance=instance)
        )
        while stack:
            node = stack.pop()
            if node.pk not in visited:
                visited.add(node)
                stack.extend(node.get_all_previous_nodes_for_bypass(instance))

        return ValidationNodeTemplate.objects.filter(pk__in=visited)
