from django.contrib import admin
from django.contrib.auth.models import User

from .assignments import AssignmentAdmin  # noqa: F401
from .base import IasoJSONEditorWidget  # noqa: F401
from .blacklisted_access_token import BlacklistedAccessTokenAdmin  # noqa: F401
from .devices import DeviceAdmin, DeviceLogAdmin  # noqa
from .metric_admin import MetricTypeAdmin, MetricValueAdmin  # noqa
from .missions import MissionWithFormsAdmin  # noqa
from .openhexa_admin import OpenHEXAInstanceAdmin, OpenHEXAWorkspaceAdmin  # noqa
from .organization_admin import OrganizationAdmin  # noqa
from .planning_configs import PlanningConfigAdmin  # noqa
from .planning_samplings import PlanningSamplingResultAdmin  # noqa: F401
from .plannings import PlanningAdmin  # noqa
from .storage_password import StoragePasswordAdmin  # noqa
from .user_admin import UserAdmin


# unregister old user admin
admin.site.unregister(User)
# register new user admin
admin.site.register(User, UserAdmin)
