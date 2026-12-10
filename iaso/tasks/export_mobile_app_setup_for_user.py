"""
This task will generate a .zip file containing a collection of .json files
that allows the user to set up the Iaso mobile app in a situation without Internet.

Even though the Iaso mobile app is designed to be used primarily offline, the
initial setup of the application requires an Internet connection. During this
first setup of the app, a number of resources are downloaded such as the org unit pyramid,
forms, plannings, entities etc. Depending on feature flags, certain resources are
skipped.

This task generates a .zip file containing all this data for a given app id an user.
This .zip file can then be parsed by the mobile app, thus simulating a user's
first login on the mobile app.
"""

import logging
import tempfile
import uuid

from django.contrib.auth.models import User
from django.core.files import File
from django.core.files.storage import default_storage
from rest_framework_simplejwt.tokens import RefreshToken  # type: ignore

from beanstalk_worker import task_decorator
from iaso.models import FeatureFlag, Project
from iaso.tasks.mobile_app_setup.api_calls import API_CALLS
from iaso.tasks.mobile_app_setup.archive import ZipArchive
from iaso.tasks.mobile_app_setup.exporter import export_app_setup
from iaso.tasks.mobile_app_setup.hooks import get_response_editors
from iaso.tasks.mobile_app_setup.progress import ExportProgress
from iaso.utils.encryption import StreamingEncryptionWriter
from iaso.utils.server_url import get_server_url


logger = logging.getLogger(__name__)

MAX_IN_MEMORY_EXPORT_SIZE = 50 * 1024 * 1024

ORG_UNITS_OUTSIDE_PYRAMID_WARNING = (
    "Warning: the project limits the org units downloaded to the user's own (LIMIT_OU_DOWNLOAD_TO_ROOTS). "
    "Entities with submissions in other org units will fail to import in the app."
)


@task_decorator(task_name="export_mobile_app_setup")
def export_mobile_app_setup_for_user(
    user_id,
    project_id,
    password,
    # Export options, used by plugins (trypelim)
    options=None,
    task=None,
):
    progress = ExportProgress(task, API_CALLS)
    progress.start()

    user = User.objects.get(id=user_id)
    project = Project.objects.get(id=project_id)
    export_name = f"mobile-app-export-{uuid.uuid4()}"
    response_editors = get_response_editors(project, options or {})

    logger.info(f"Creating encrypted zip file {export_name}")
    with tempfile.SpooledTemporaryFile(max_size=MAX_IN_MEMORY_EXPORT_SIZE) as encrypted_zip:
        with StreamingEncryptionWriter(encrypted_zip, password) as stream, ZipArchive(stream) as archive:
            export_app_setup(
                server_url=get_server_url(),
                archive=archive,
                app_id=project.app_id,
                api_calls=API_CALLS,
                progress=progress,
                access_token=str(RefreshToken.for_user(user).access_token),
                response_editors=response_editors,
            )

        encrypted_zip.seek(0)
        file_name = default_storage.save(f"export-files/{export_name}.zip", File(encrypted_zip))

    message = f"Mobile app setup zipfile was created for user {user.username} and project {project.name}."
    # Online, the app downloads the org units of these submissions separately, which the export can't reproduce.
    if project.has_feature(FeatureFlag.ENTITY) and project.has_feature(FeatureFlag.LIMIT_OU_DOWNLOAD_TO_ROOTS):
        logger.warning(ORG_UNITS_OUTSIDE_PYRAMID_WARNING)
        message = f"{message} {ORG_UNITS_OUTSIDE_PYRAMID_WARNING}"
    task.report_success_with_file(
        message=message,
        file_name=file_name,
    )
    return task
