import argparse
import contextlib
import os
import random
import re
import string
import subprocess
import sys

from additional_projects import create_projects, link_new_projects_to_main_data_source
from create_submission_with_picture import create_submission_with_picture
from data_collection import setup_instances
from default_healthFacility_form import setup_health_facility_level_default_form
from entities import (
    create_entity_types,
    create_forms_and_entities,
)
from iaso_api_client import IasoClient
from micro_planning import setup_users_teams_micro_planning
from org_unit_pictures import associate_favorite_picture
from pyramid import setup_orgunits
from registry import setup_registry
from review_change_proposal import setup_review_change_proposal
from user_roles_permissions import create_user_role


# Get the setuper directory path
SETUPER_DIR = os.path.dirname(os.path.abspath(__file__))
# The repo root is where docker-compose.yml lives, one level up from setuper/
REPO_ROOT_DIR = os.path.dirname(SETUPER_DIR)
# Change the working directory to the setuper directory
os.chdir(SETUPER_DIR)

seed_default_health_facility_form = True

seed_instances = True

seed_entities = True

seed_registry = True

seed_review_change_proposal = True


def create_local_django_superuser(username, password, email=None):
    """
    Create a Django superuser directly inside the local `iaso` docker compose
    service, via `manage.py createsuperuser --noinput`, so the setuper can run
    end-to-end without the manual `docker compose exec iaso ./manage.py
    createsuperuser` step.
    """
    email = email or f"{username}@example.com"
    print(f"Creating local Django superuser '{username}' via docker compose...")
    result = subprocess.run(
        [
            "docker",
            "compose",
            "exec",
            "-T",
            "-e",
            f"DJANGO_SUPERUSER_USERNAME={username}",
            "-e",
            f"DJANGO_SUPERUSER_PASSWORD={password}",
            "-e",
            f"DJANGO_SUPERUSER_EMAIL={email}",
            "iaso",
            "./manage.py",
            "createsuperuser",
            "--noinput",
        ],
        cwd=REPO_ROOT_DIR,
        capture_output=True,
        text=True,
    )

    if result.returncode != 0:
        if "already taken" in result.stderr:
            print(f"Local Django superuser '{username}' already exists, reusing it.")
        else:
            print(result.stdout)
            print(result.stderr)
            sys.exit("ERROR: could not create the local Django superuser")
    else:
        print(f"Local Django superuser '{username}' created.")


def admin_login(server_url, username, password):
    iaso_admin_client = IasoClient(server_url=server_url)
    iaso_admin_client.authenticate_with_username_and_password(
        username=username,
        password=password,
    )
    return iaso_admin_client


def setup_account(
    account_name, server_url, username, password, create_main_org_unit, create_demo_form, dev_features=False
):
    data = {
        "account_name": account_name,
        "user_username": account_name,
        "user_first_name": account_name,
        "user_last_name": account_name,
        "password": account_name,
        "modules": [
            "DEFAULT",
            "REGISTRY",
            "PLANNING",
            "ENTITIES",
            "DATA_COLLECTION_FORMS",
            "DHIS2_MAPPING",
            "DATA_VALIDATION",
            "PAYMENTS",
        ],
        "feature_flags": [
            "SHOW_HOME_ONLINE",
            "SHOW_BENEFICIARY_TYPES_IN_LIST_MENU",
            "SHOW_LINK_INSTANCE_REFERENCE",
            "ALLOW_CATCHMENT_EDITION",
            *(["SHOW_DEV_FEATURES"] if dev_features else []),
        ],
        "create_main_org_unit": create_main_org_unit,
        "create_demo_form": create_demo_form,
        "enforce_password_validation": False,
    }
    iaso_admin_client = admin_login(server_url, username, password)
    iaso_admin_client.post("/api/setupaccount/", json=data)

    # make sure we use that connection afterwards so we are connected as the account admin and not the ADMIN_USER_NAME
    iaso_client = IasoClient(server_url)
    iaso_client.authenticate_with_username_and_password(
        username=account_name,
        password=account_name,
    )
    return iaso_client


def validate_account_name(name: str) -> str:
    if not name:  # the user didn't pass a name as parameter
        return "".join(random.choices(string.ascii_lowercase, k=7))

    # In all the places where this name is used, the shortest field is the Django User.username (150 chars)
    # However, the setuper can create multiple accounts with a '.xx' suffix, so we need to keep some space
    NAME_MAX_LENGTH = 147
    if len(name) > NAME_MAX_LENGTH:
        raise Exception(f"Account name is too long - {NAME_MAX_LENGTH} characters maximum")

    # I wanted to include "-" in the pattern, but the API converts them to "." and then it breaks stuff later on
    # Not sure how accents in app_id will be handled, so let's avoid them out of caution
    pattern = re.compile("[A-Za-z0-9]+")
    if not pattern.fullmatch(name):
        raise Exception("Account name must be alphanumeric (0-9, a-z, A-Z)")

    return name


def create_account(
    server_url: str,
    username: str,
    password: str,
    optional_account_name: str,
    additional_projects: bool,
    create_main_org_unit: bool,
    create_demo_form: bool,
    dev_features: bool = False,
):
    account_name = validate_account_name(optional_account_name)
    print("Creating account:", account_name)
    iaso_client = setup_account(
        account_name, server_url, username, password, create_main_org_unit, create_demo_form, dev_features
    )
    setup_orgunits(iaso_client=iaso_client)
    create_user_role(iaso_client)

    if seed_default_health_facility_form:
        setup_health_facility_level_default_form(account_name, iaso_client=iaso_client)
        create_submission_with_picture(account_name, iaso_client=iaso_client)

    if seed_registry:
        setup_registry(account_name, iaso_client=iaso_client)

    if seed_instances:
        setup_instances(account_name, iaso_client=iaso_client)
        associate_favorite_picture(iaso_client=iaso_client)

    if seed_entities:
        print("Attempting to create entity")
        create_forms_and_entities(iaso_client=iaso_client)

    if additional_projects:
        create_projects(account_name, iaso_client=iaso_client)
        link_new_projects_to_main_data_source(account_name, iaso_client=iaso_client)
        create_entity_types(iaso_client=iaso_client)
        setup_users_teams_micro_planning(account_name, iaso_client=iaso_client)

    if seed_review_change_proposal:
        setup_review_change_proposal(account_name, iaso_client=iaso_client)

    print("-----------------------------------------------")
    print("Account created:", account_name)
    print(f"Login at {server_url} with\n\tlogin: {account_name} \n\tpassword: {account_name}")
    print("-----------------------------------------------")
    return account_name


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Provide credentials for the setuper")
    parser.add_argument("-u", "--username", type=str, help="User name")
    parser.add_argument("-p", "--password", type=str, help="Password")
    parser.add_argument("-s", "--server_url", type=str, help="Server URL")
    parser.add_argument("-n", "--name", help="Account name (max 147 characters; a-z, A-Z, 0-9)")
    parser.add_argument("-a", "--additional_projects", action="store_true")
    # Added a new flag to control the creation of the main org unit
    parser.add_argument(
        "--create_main_org_unit",
        action="store_true",
        help="Flag to create the main organizational unit (default: False)",
    )
    parser.add_argument("--create_demo_form", action="store_true", help="Flag to create a demo form (default: False")
    parser.add_argument(
        "--dev_features",
        action="store_true",
        help="Enable the SHOW_DEV_FEATURES account feature flag to see pages still in development (default: False)",
    )
    parser.add_argument(
        "--local",
        action="store_true",
        help=(
            "Create a fresh Django admin via `docker compose exec ... manage.py createsuperuser` "
            "on the local stack, then use those credentials to set up the account "
            "(no need to run createsuperuser manually or configure credentials.py)."
        ),
    )

    args = parser.parse_args()
    server_url = args.server_url
    username = args.username
    password = args.password
    account_name = args.name
    additional_projects = args.additional_projects
    create_main_org_unit = args.create_main_org_unit
    create_demo_form = args.create_demo_form

    if args.local:
        server_url = server_url or "http://localhost:8081"
        username = username or "admin_" + "".join(random.choices(string.ascii_lowercase, k=7))
        password = password or "".join(random.choices(string.ascii_letters + string.digits, k=16))
        create_local_django_superuser(username, password)
    elif server_url is None or username is None or password is None:
        from credentials import ADMIN_PASSWORD, ADMIN_USER_NAME, SERVER

        with contextlib.suppress(ModuleNotFoundError):
            server_url = SERVER if server_url is None else server_url

        with contextlib.suppress(ModuleNotFoundError):
            password = ADMIN_PASSWORD if (username is None and password is None) else password

        with contextlib.suppress(ModuleNotFoundError):
            username = ADMIN_USER_NAME if username is None else username

    if not server_url or not username or not password:
        sys.exit("ERROR: Values for server url, user name and password are all required")

    create_account(
        server_url,
        username,
        password,
        account_name,
        additional_projects,
        create_main_org_unit,
        create_demo_form,
        args.dev_features,
    )
