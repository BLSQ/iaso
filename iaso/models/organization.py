from django.core.validators import MinLengthValidator
from django.db import models

from iaso.models.common import CreatedAndUpdatedModel


class Organization(CreatedAndUpdatedModel):
    """Groups accounts (workspaces) and owns what they share: pyramids, base data layers and configuration."""

    name = models.TextField(unique=True, validators=[MinLengthValidator(1)])

    def __str__(self):
        return self.name
