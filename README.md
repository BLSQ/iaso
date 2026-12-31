# [Iaso : a geospatial data management platform](https://www.bluesquarehub.com/iaso/)

![Iaso license](https://img.shields.io/github/license/BLSQ/iaso)
![Python version](https://img.shields.io/badge/python-3.9-blue)
![Commit activity](https://img.shields.io/github/commit-activity/m/BLSQ/iaso)
![Contributors](https://img.shields.io/github/contributors-anon/BLSQ/iaso)
![Python tests](https://img.shields.io/github/actions/workflow/status/BLSQ/iaso/main.yml?label=python%20tests)

Full documentation is at [docs.openiaso.com](https://docs.openiaso.com/)

# Introduction

Iaso is a georegistry and data collection web platform structured around
trees of organization units (also known a master lists)

The main tasks it allows accomplishing are:

- Data collection using [XLSForm](https://xlsform.org/) forms linked
  to org units through a mobile application.
- Import, comparison and merging of multiple Org Units' trees, both
  through a web application and an API allowing manipulation through
  data science tools like [Jupyter notebooks](https://jupyter.org/).
- Validation of received data for Org Units' trees and forms.
- Exports of the Org Units' trees and form data, either in csv, xlsx,
  [GeoPackage](https://www.geopackage.org/) or through an api.

[Video presentation of IASO](https://fosdem.org/2021/schedule/event/iaso/) at FOSDEM 2021, with slides.

## Long Intro

Iaso is a platform created to support geo-rich data collection efforts, mainly in public health in
emerging countries. The key feature that it supports is that any survey is linked to an organizational
unit that is part of a canonical hierarchy. Each one of these org. units can have a location and a
territory. The mobile data collection tool can be used to enrich this hierarchy with additional GPS
coordinates, names corrections, etc ... which can then be validated by officials of the organizations
in question through the web dashboard. This leads to continuous improvements of the geographic references
available through the routine activities already planned. e.g. locating and registering health facilities while
investigating malaria cases.

The tool has been used in multiple data collection efforts, notably in the domain of Performance Based Financing
of health services in D.R. Congo, Niger, Cameroon and Nigeria and is more and more used to compare multiple
versions of official organisational hierarchies when a canonical one needs to be rebuilt (for example
to rebuild a school map for DRC). To help for this type of project,
we provide location selection interfaces, multiple levels of audits and an API open to data scientists for analysis
and mass edits.

Iaso has been created by the company [Bluesquare](https://bluesquarehub.com/), specialised in software and services
for public health, and has become open source under the MIT License in November 2020.

Iaso is made of a white labeled Android application using Java/Kotlin, reusing large parts of the ODK projects,
and a web platform programmed using Python/GeoDjango on top of PostGIS. Frontend is mainly React/Leaflet.
One of the aims is the ease of integration with other platforms. We already have csv and geopackage imports and
exports and target easy integration with OSM.

## Structure

This repository contains Iaso frontend and backend, respectively in Python Django and JS React. They interact
via an API implemented via Django rest framework, all data is stored in Postgresql or the media/ directory.

A companion mobile app for Android allow submitting Form and creating org unit.

Form can also be filled in a web interface via the Enketo companion service. Both Iaso and Enketo need to be
configured to work together. It is possible to run an Enketo service locally, see Enketo section below.

More documentation on the Front End part is present in
[hat/assets/README.rst](hat/assets/README.rst)

## Data Model / Glossary

IASO inspired its terminology both from ODK and from DHIS2.
We will highlight some equivalences that might help you.

This is not (yet) the complete Data Model, but here are the main concepts/model in Iaso:

- Iaso is multi tenant. Tenant are called and represented by the model `Account`. It represents roughly one client org or country. It also represents the natural limit of right for a user.
- Each Django's User has a linked Iaso `Profile` that link it to an `Account` and store extra parameters for the user.
- Each tenant can have multiple `Project`. Projects are linked to one android version App via the `app_id`. We use the link to control what a user can see from that app.
- `DHIS2` is a standard server application and web UI in the industry to handle Health Data. Iaso can import and export data (forms and org unit) to it.
- `OrgUnit` (Organizational Unit) is a Node of the GeoRegistry tree. e.g a particular Country, City or Hospital. each belonging to each other via a `parent` relationship.
    - They can have a type `OrgUnitType` e.g. Country, City, Hospital
    - they can belong to multiple `Group`, e.g. Urban Region or Campaign 2017
    - DHIS2 has the concept of `Group` but not `Type` so when importing from a DHIS2 Instance all the type will be Unknown and OrgUnit will belong to group like `Clinic`
    - `GroupSet` are Group of group. Used when we export Group to DHIS2
    - OrgUnit may have a position in space, it can be an area, the `geom` field is then used, or just a Point, the `location` field is then used.
        - It's technically possible to have both
        - a OrgUnit may have no geographical info
        - a OrgUnit may geographically be outside its parent.
- `DataSource` links OrgUnit and Group imported from the same source, e.g a DHIS2 instance, a CSV or a GeoPackage.
    - A `source_ref` on the imported instance is used to keep the reference from the original source, so we can match it again in the future (when updating the import or exporting it back)
    - `SourceVersion` is used to keep each version separated. e.g. each time we import from DHIS2 we create a new version.
    - OrgUnit (for their parent) and Group should only reference other OrgUnit and Group in the same version. (This is not enforced everywhere yet)
- `Task` are asynchronous function that will be run by a background worker in production. eg: Importing Data from DHIS2. see Worker section below for more info.
- `Form` is the definition of a Form (list of question and their presentation).
    - The model contain the metadata, the actual definition is done in a `XSLForm` as an attached file.
    - Form are linked to one or more Project. This is used to know which Form are presented in the Mobile App.
    - Form can have multiple versions
- `Instance` or Form instance is the `Submission` of a form. A form that has actually been filed by a user.
    - Instance can be GeoTagged and/or linked to a OrgUnit
    - Note: We are moving to use Submission everywhere in the UI, but it is still in progress. please submit PR.
    - Submission cannot be done via the Iaso UI itself but through Enketo or the Mobile App.
- `EntityType` represents a type of person or object to which we want to attach multiple submissions to track said submissions in time and across OrgUnits.
- `Entity` represents an actual person or object, defined by its `EntityType`. A concrete example is given in the docstrings of [iaos.models.entity](iaso/models/entity.py)
- `APIImport` are used to log some request from the mobile app, so we can replay them in case of error. See [vector_control Readme](hat/vector_control/README.md)
- `audit.Modification` are used to keep a history of modification on some models (mainly orgunit). See [audit readme](hat/audit/README.md)
- `Link` are used to match two OrgUnit (in different sources or not) that should be the same in the real world. Links have a confidence score indicating how much we trust that the two OrgUnit are actually the same.

They are usually generated via `AlgorithmRun`, or the matching is done in a Notebook and uploaded via the API.

# Development environment

## Local setup with uv (without Docker)

[uv](https://docs.astral.sh/uv/) is a fast Python package manager that can replace pip/virtualenv. Use it to run the backend locally without Docker.

### Install uv

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
```

Or via Homebrew on macOS:

```bash
brew install uv
```

### Create a virtual environment and sync dependencies

```bash
# Create a venv pinned to the project's Python version
uv venv

# Activate it
source .venv/bin/activate

# Install all dependencies from pyproject.toml (and lock file if present)
uv sync
```

`uv sync` reads `pyproject.toml` (and `uv.lock` if it exists), resolves dependencies and installs them into the active venv. Run it again whenever `pyproject.toml` changes.

### Running the Django server locally

Once dependencies are synced, you can run Django commands directly:

```bash
uv run ./manage.py migrate
uv run ./manage.py runserver
```

> **Note:** You still need a running PostgreSQL (with PostGIS) database. You can either use the Docker `db` service (`docker compose up db`) or a locally installed PostgreSQL.

### Node.js and npm (native frontend)

Frontend tooling is pinned to the same versions as Docker/CI (`node:22.23.4`, `npm@11.19.0`) via `package.json` (`engines` + `packageManager`), `.nvmrc`, and `.npmrc` (`engine-strict=true`). Wrong versions will fail `npm ci` / `npm install`.

```bash
# Node (nvm, fnm, or asdf all read .nvmrc)
nvm install   # or: fnm use / asdf install
nvm use

# npm via Corepack (ships with Node 22) — do not add npm as a dependency
corepack enable
corepack prepare npm@11.19.0 --activate

node -v   # v22.23.4
npm -v    # 11.19.0
npm ci
```

## Transition from `pip` to `uv`
IASO transitioned from `pip` to `uv` in July 2026. If you installed IASO before that, there are some things you might need to do to pull the latest changes and make your project work with `uv`:
- if you are using a docker image: rebuild the latest image with `docker compose build iaso`
- if you are using a local installation (no docker):
  - install `uv`: https://docs.astral.sh/uv/getting-started/installation/
  - run `uv sync` to generate a virtual environment and install dependencies (at the root of the project, in `.venv`)
      - if you already have a virtual environment, you can `uv sync --active` to let `uv` recreate the virtual environment in the same place


## Setup (Docker)

A running local instance for development can be spin up via docker compose which will install and
configure all dep in separate container. As such your computer should only need:

- [git](https://git-scm.com/)
- [docker](https://docs.docker.com/engine/installation/)
- [docker compose](https://docs.docker.com/compose/)

If docker compose give you trouble, make sure it can connect to the
**docker daemon**.

If you use an Apple Silicon Mac, ensure `export DOCKER_DEFAULT_PLATFORM=linux/amd64` is set.

A `pgdata-iaso` folder, containing the database data, will be created in the parent directory of the git repository.

### 1. Environment variables

The docker-compose.yml file contains sensible defaults for the Django
application.

Other environment variables can be provided by a [.env
file](https://docs.docker.com/v17.12/compose/environment-variables/#the-env-file).

As a starting point, you can copy the sample .env.example file and edit it
to your needs.

```bash
cp .env.example .env
```

> **note**
>
> all the commands here need to be run in the project directory, where you cloned the repository

### 2. Build the containers

This will build and download the containers.

```bash
docker compose build
```

### 3. Start the database

```bash
docker compose up db
```

(if you get this message: "Database is uninitialized and superuser password is not specified. You must specify POSTGRES_PASSWORD"
you can set POSTGRES_PASSWORD=postgres in the .env file )

### 4. Run migrations

In a separate bash (without closing yet the started db), launch the migrations

```bash
docker compose run --rm iaso manage migrate
```

(If you get a message saying that the database iaso does not exist, you can connect to your postgres instance using

```bash
psql -h localhost -p 5433 -U postgres
```

then type

```sql
create database iaso;
```

to create the missing database.)

(If you get a message saying that /opt/app/entrypoint.sh does not exist, you need to disable auto crlf from github, more details: https://stackoverflow.com/questions/38905135/why-wont-my-docker-entrypoint-sh-execute)

```bash
git config --global core.autocrlf input
git rm --cached -r .
git reset --hard
```

Then rebuild & migration

```bash
docker compose build
docker compose run --rm iaso manage migrate
```

### 5. Start the server

To start all the containers (backend, frontend, db)

```bash
docker compose up
```

If you get a message saying that entrypoint.sh cannot be find and working on **Windows**, the git repository has an entry point script with Unix line endings (\n). But when the repository was checked out on a windows machine, git decided to try and be clever and replace the line endings in the files with windows line endings (\r\n).
The solution is to disable git's automatic conversion:

```bash
git config --global core.autocrlf input
```

Reset the repo (make sure you don't have unpushed changes):

```bash
git rm --cached -r .
git reset --hard
```

And then rebuild:

```bash
docker compose build
```

The web server should be reachable at `http://localhost:8081` (you
should see a login form).

The `docker-compose.yml` file describes the setup of the containers. See section below for a lit

### 6. Create a superuser

To log in to the app or the Django admin, a superuser needs to be created
with:

```bash
docker compose exec iaso ./manage.py createsuperuser
```

You can now log in at the admin section: `http://localhost:8081/admin`.

Then additional users with custom groups and permissions can be added
through the Django admin or loaded via fixtures.

### 7. Create and import data

To create the initial account, project and profile, do the following:

```bash
docker compose exec iaso ./manage.py create_and_import_data
```

And run the following command to populate your database with a tree of
org units (these are childcare schools in the West of DRC):

```bash
docker compose exec iaso ./manage.py tree_importer \
    --org_unit_csv_file iaso/fixtures/seed_data/schools.csv \
    --data_dict iaso/fixtures/seed_data/schools_data_dict.json \
    --source_name wb_schools_2019 \
    --version_number=1 \
    --project_id=1\
     --main_org_unit_name maternelle
```

You can now log in on `http://localhost:8081`

Alternatively to this step and following steps you can import data from DHIS2 see section below.

### 8. Create a form

Run the following command to create a form:

```bash
docker compose exec iaso ./manage.py create_form
```

At this point, if you want to edit forms directly on your machine using
Enketo, go to the Enketo setup section of this README (down below).

Once you are done, you can click on the eye for your newly added form,
click on "+ Create", tap a letter, then enter, select the org unit, then
click "Create submission".

If Enketo is running and well setup, you can fill the form now.

### 9. Create other cool stuff

You can now start to develop additional features on Iaso!

### 10. Import OrgUnit, Forms and Submission from DHIS2

Alternatively or in addition to steps 7-8, you can import data from the DHIS2 demo server (play.dhis2.org).

First find a running version from play.dhis2.org.
Take the most recent as the other ones may return a 404.
Follow the link, eg: https://play.im.dhis2.org/stable-2-40-3-1
In this example the version is 2.40.3.1.
Pass it to docker compose run:

In a new bash, run the command

```bash
docker compose run --rm iaso manage seed_test_data --mode=seed --dhis2version=2.40.3.1
```

The hierarchy of OrgUnit, group of OrgUnit, Forms, and their Submissions will be imported. Type of OrgUnit are not
handled at the moment

you can then log in through <http://127.0.0.1:8081/dashboard> with :

- user : testemail2.37.7.1
- password: testemail2.37.7.1

### 11. Activating the Polio plugin (optional)

Set the PLUGINS environment variable to `polio`.
You can do so by adding the following line in your root .env:

```python
PLUGINS=polio
```

## Run commands inside the docker

Each docker container uses the entrypoint.

The `entrypoint.sh` script offers a range of commands to start services or
run commands. The full list of commands can be seen in the script. The
pattern to run a command is
`docker compose run <container-name> <entrypoint-command> <...args>`

The following are some examples:

- Run tests `docker compose exec iaso ./manage.py test`
- Create a shell inside the container`docker compose run iaso bash`
- Run a shell command `docker compose run iaso eval curl http://google.com`
- Run Django manage.py `docker compose exec iaso ./manage.py help`
- Launch a python shell `docker compose exec iaso ./manage.py shell`
- Launch a postgresql shell `docker compose exec iaso ./manage.py dbshell`
- Create pending ORM migration files `docker compose exec iaso ./manage.py makemigrations`
- Apply pending ORM migrations `docker compose exec iaso ./manage.py migrate`
- Show ORM migrations `docker compose exec iaso ./manage.py showmigrations`
- Complie SCSS files for templates `docker compose exec iaso ./manage.py compilescss`
- To run a background worker `docker compose run iaso manage tasks_worker` (see section Background tasks & Worker)

## Containers and services

The list of the main containers:

- iaso The python backend in [Django](https://www.djangoproject.com/)
- frontend The React frontend (Vite dev server)
- db [PostgreSQL](https://www.postgresql.org/) database

All the container definitions for development can be found in the
`docker-compose.yml`.

> **note**
>
> Postgresql uses Django ORM models for table configuration and
> migrations.

You can also have a dhis2 and db_dhis2 docker, refer to section below.

### note : docker compose run VS docker compose exec

Run launch a new docker container, Exec launch a command in the existing container.

So `run` will ensure the dependencies like the database are up before executing. `exec` main advantage is that it is faster
but the containers must already be running (launched manually)

`run` will launch the entrypoint.sh script but exec will take a bash command to run which is why if you want
to run the django manage.py you will need to use `run iaso manage` but `exec iaso ./manage.py`

Also take care that `run` unless evoked with the `--rm` will leave you with a lot of left over containers that take up
disk space and need to be cleaned occasionally with `docker compose rm` to reclaim disk space.

### Python code coverage

```bash
# just what you really want
docker compose exec iaso coverage run ./manage.py test iaso.tests.api.test_orgunits_parquet --keepdb
# or launch all the tests
docker compose exec iaso coverage run ./manage.py test


# then generate the html report
docker compose exec iaso coverage html
docker compose exec iaso coverage report --format=total

# serve the htmlcov volume (probably owned by root, so need sudo)
sudo python3 -m http.server 8000 --directory htmlcov
```

then browse the report via : http://127.0.0.1:8000

you might want to check first the modified files between your branch and develop : `git diff --name-only origin/develop...HEAD | grep '\.py$'`

## Enketo

To submit and edit existing form submission from the browser, an Enketo service is needed.

To enable the Enketo editor in your local environment, include the additional docker compose configuration file for Enketo. Do so by invoking docker compose with both files.

```
docker compose -f docker-compose.yml -f docker/docker-compose-enketo.yml up
```

The first time the docker image is launched, it will download dependencies and do a build witch may take a few minutes. Subsequents launches are faster.

Set these variables in your `.env` (see `.env.example`):

```
ENKETO_API_TOKEN="enketo_dev_token"
ENKETO_DEV_IASO_HOST="iaso:8081"
ENKETO_SIGNING_SECRET="supersecret"
ENKETO_URL="http://enketo:8005/"
```

`ENKETO_DEV_IASO_HOST` is the host:port the Enketo container uses to reach Iaso. Enketo's server downloads forms, media and attachments from Iaso, but it can't reach Iaso via `localhost:8081` like your browser does, so in local dev Iaso rewrites `localhost:8081` / `127.0.0.1:8081` to this value in the URLs it gives to Enketo. Use `iaso:8081` when Iaso runs in docker compose, or `host.docker.internal:8081` when Iaso runs on your host. Setting it also makes Iaso rewrite the form URL returned by Enketo from `enketo:8005` to `localhost:8005` so your browser can open it. Leave it unset in deployed environments.

> `ENKETO_DEV` was replaced by `ENKETO_DEV_IASO_HOST`. If your `.env` still has `ENKETO_DEV="true"`, replace it, otherwise forms won't load in Enketo.

If the Iaso UI shows "Enketo is not available", the Enketo container is not running or `ENKETO_URL` is wrong.

You can check that the server is correctly launched. By going to http://localhost:8005

To seed your DB with typical example forms editable by Enketo, see the Import data from DHIS2 section

## Database restore and dump

To create a copy of your iaso database in a file (dump) you can use:

```bash
docker compose exec db pg_dump -U postgres iaso  -Fc > iaso.dump
```

The dumpfile will be created on your host. The `-Fc` meant it will use an optimised Postgres format (which take less place). If you want the plain sql command use `-Fp`

### To restore a dump file that you made or that somebody sent you

0. Ensure the database server is running but not the rest. Close your docker compose, ensure it is down with `docker compose down`
1. Launch the database server with `docker compose up db`
2. Choose a name for you database. In this example it will be `iaso5`
   You can list existing databases using `docker compose exec db psql -U postgres -l`
3. Create the database `docker compose exec db psql -U postgres -c "create database iaso5"`
4. Restore the dump file to put the data in your database

```bash
cat iaso.dump | docker compose exec -T db pg_restore -U postgres -d iaso5 -Fc --no-owner /dev/stdin
```

5. Edit your `.env` file to use to this database in the `RDS_DB_NAME` settings.
6. Start Iaso. Cut your docker compose (see 0) and relaunch it fully. Warning: Modification in your .env file are not taken into account unless you entirely stop your docker compose

## Health

On the /health/ url you can find listed the Iaso version number, environment, deployment time, etc... that might help you understand how this server instance is deployed for debugging. e.g. https://iaso.bluesquare.org/health/

## Local DHIS2

Experimental. For development if you need a local dhis2 server, you can spin up one in your docker compose by using the `docker/docker-compose-dhis2.yml ` configuration file.

Replace your invocations of `docker compose` by `docker compose -f docker-compose.yml -f docker/docker-compose-dhis2.yml` you need to specify both config files. e.g. to launch the cluster:

```bash
docker compose -f docker-compose.yml -f docker/docker-compose-dhis2.yml up
```

The DHIS2 will be available on your computer on http://localhost:8080 and is reachable from Iaso as http://dhis2:8080. The login and password are admin / district. If you use it as an import source do not set a trailing /

Database file are stored in `../pgdata-dhis2` and dhis2 log and uploaded files in `docker/DHIS2_home`.

### Sample dhis2 database

You will probably require some sample data in your instance. It is possible to
populate your DHIS2 server with sample data from a database dump like it's done
for the official play servers. The DHIS2 database take around 3 GB.

The steps as are follow:
Download the file, stop all the docker, remove the postgres database directory, start only the database docker, load the database dump and then restart everything.

```bash
wget https://databases.dhis2.org/sierra-leone/2.36.4/dhis2-db-sierra-leone.sql.gz
docker compose down
sudo rm ../pgdata-dhis2 -r
docker compose up db_dhis2
zcat dhis2-db-sierra-leone.sql.gz| docker compose exec -T db_dhis2 psql -U dhis dhis2 -f /dev/stdin
docker compose up
cd Projects/blsq/iaso
docker compose up dhis2 db_dhis2
```

### Setting up Single Sign On (SSO) with you local DHIS2

If you want to test the feature with your local dhis2 you can use the following step. This assumes you are running everything in Dockers

0. Launch DHIS2 with iaso within docker compose
   `docker compose -f docker-compose.yml -f docker/docker-compose-dhis2.yml up`
   With the default docker compose setup, iaso is on port 8081 and dhis2 on port 8081 on your machine
1. These step assume you have loaded your DHIS2 with the play test data, but it's not mandatory. To see how to do it, look at previous section
2. Configure an Oauth client in DHIS2: open http://localhost:8080/dhis-web-settings/index.html#/oauth2
3. Add new client:
    - Name : what you want
    - ClientId: What you want (must be the same as your external credential in Iaso)
    - Client Secret : there is one generated, copy it and save it for a latter step
    - Grant Type: check Authorization code
    - Redirect URI : http://localhost:8081/api/dhis2/{same as client id}/login/

4. Setup external credential in iaso
    1. open admin http://localhost:8081/admin/
    2. go to External Credentials | http://localhost:8081/admin/iaso/externalcredentials/
    3. Add external credentials on the top right | http://localhost:8081/admin/iaso/externalcredentials/add/
    4. Account: The account for which you want to enable dhis2 auth
    - Name : Same as DHIS2 Client ID
    - Login : http://dhis2:8080/
    - Password: the client secret you saved in step 2
    - Url: http://localhost:8081/

5 Create a new user in Iaso, grant it some right

6. In DHIS2 retrieve the id for the user
    - Current way I have found it is to go to http://localhost:8080/api/me and copy the id field
    - But you can also find a user here, and it's in the url http://localhost:8080/dhis-web-user/index.html#/users

7. Add the dhis2 id to the Iaso user : Open the target user in the iaso Admin http://localhost:8081/admin/iaso/profile/ and add it to the dhis2 id field, save.

8. Log out from iaso or in a separate session/container
9. Try the feature by opening : http://localhost:8080/uaa/oauth/authorize?client_id={your_dhis2_client_id}&response_type=code

## Local ClamAV

[ClamAV](https://docs.clamav.net/) is an open-source antivirus that can be used by Iaso to scan files that are uploaded by users.

This feature is experimental. For development, if you need a local ClamAV server, you can start one up in your docker compose by using the `docker/docker-compose-clamav.yml ` configuration file.

Replace your invocations of `docker compose` by `docker compose -f docker-compose.yml -f docker/docker-compose-clamav.yml`. You need to specify both config files. e.g. to launch the cluster:

```bash
docker compose -f docker-compose.yml -f docker/docker-compose-clamav.yml up
```

To start scanning files, you'll need to set two environment variables in Iaso:

- `CLAMAV_ACTIVE` set to `True`, in order to tell the backend that file uploads must be scanned (default = `False`)
- `CLAMAV_FQDN` set to the address that Iaso can use to reach your ClamAV instance (`localhost` in a local IASO installation without Docker, `clamav` in a IASO installation with Docker)

Iaso and ClamAV will communicate over the default ClamAV port, `3310`, through a TCP socket.
If you need to use another port, you'll need to edit the `docker/docker-compose-clamav.yml` file and provide the new port to Iaso through the `CLAMAV_PORT` environment variable.

## Local SSO

Iaso can log users in through the WHO (Microsoft Entra ID) and WFP (CIAM) identity providers. To try these logins locally without the real providers, `docker/docker-compose-sso.yml` runs a mock OAuth2 / OpenID Connect server ([mock-oauth2-server](https://github.com/navikt/mock-oauth2-server)) on http://localhost:8090. It plays both providers: `/who/...` for WHO and `/wfp/...` for WFP.

1. Start the mock server:

   ```bash
   # Iaso running in docker compose
   docker compose -f docker-compose.yml -f docker/docker-compose-sso.yml up
   # Iaso running outside docker
   docker compose -f docker/docker-compose-sso.yml up
   ```

2. Configure Iaso in your `.env` and restart it. The browser goes to the login page through `localhost`, while Iaso calls the token and userinfo endpoints itself: from inside docker compose, replace `localhost:8090` by `mock-oidc:8080` in the `*_TOKEN_URL` and `*_USERINFO_URL` variables.

   ```bash
   # WHO
   SSO_WHO_CLIENT_ID=iaso-local-who
   SSO_WHO_TENANT_ID=local-tenant
   SSO_WHO_CLIENT_SECRET=local-secret
   SSO_WHO_ACCOUNT=1  # id of the account in which the WHO users are created
   SSO_WHO_AUTHORIZE_URL=http://localhost:8090/who/authorize
   SSO_WHO_TOKEN_URL=http://localhost:8090/who/token
   SSO_WHO_USERINFO_URL=http://localhost:8090/who/userinfo

   # WFP
   WFP_AUTH_CLIENT_ID=iaso-local-wfp # if you enable this with PLUGINS=wfp_auth, you'll get an error, don't enable the plugin
   WFP_AUTH_ACCOUNT=my_account  # name of the account in which the WFP users are created
   WFP_AUTH_AUTHORIZE_URL=http://localhost:8090/wfp/authorize
   WFP_AUTH_TOKEN_URL=http://localhost:8090/wfp/token
   WFP_AUTH_USERINFO_URL=http://localhost:8090/wfp/userinfo
   ```

3. Open http://localhost:8081/login/ and click one of the SSO buttons. On the mock's login form, the username is the user id at the provider (`sub`), and the claims are what the provider returns about the user. Iaso matches existing users by email. For WHO, `tid` must be the `SSO_WHO_TENANT_ID`:

   ```json
   {"email": "jane.doe@example.com", "given_name": "Jane", "family_name": "Doe", "tid": "local-tenant"}
   ```

   To log in again with another user, log out of Iaso: the mock keeps no session.

The mock accepts any client id and secret, and it doesn't check the claims you type. It also accepts a token request without the PKCE verifier, which the real providers reject: the unit tests check that Iaso sends it.

## Ngrok

Install from [ngrok.com](https://ngrok.com/), then tunnel Django:

```shell
ngrok http 8081
```

Run Iaso on 8081 as you usually do (`python manage.py runserver 8081` or docker compose).

**Mobile app:** developer mode (tap the Iaso icon 10 times at start) → ⋮ → **Change server URL** → the ngrok `https://…` URL → refresh data. You can keep `npm run dev` for the web UI on localhost.

**Why not `npm run dev` for the web UI on ngrok?** In dev, Django serves the page on 8081 but Vite serves the JavaScript on 3000. A tunnel on 8081 does not expose Vite, and a browser on your ngrok URL cannot load `localhost:3000`. That split already existed with Webpack. Vite’s dev setup is harder to fold behind Django (lots of small requests, different dev-only URLs), so we do not support “full dev + one ngrok URL” today—use `TEST_PROD` below instead.

**Web UI on the ngrok URL:** serve the built frontend from Django:

Docker:

```shell
TEST_PROD=true docker compose up
```

Host:

```shell
npm run build:prod
TEST_PROD=true python manage.py runserver 8081
```

Then open the ngrok URL. After frontend changes: `npm run build:prod` (host), or `TEST_PROD=true docker compose run --rm frontend` (Docker).

## Testing and service forms from Iaso App In Android Studio Emulator

In this case you don't need Ngrok, the emulator considers that `10.0.2.2` points to `127.0.0.1` on the computer running the emulator, so if you have for example your django server running on `http://127.0.0.1:8001` (In android emulator this becomes `http://10.0.2.2:8001`

## SSO with DHIS2

You can use DHIS2 as identity provider to login on Iaso. It requires a little configuration on DHIS2 and Iaso in order
to achieve that.

### 1 - Setup OAuth2 clients in DHIS2

In DHIS2 settings you must set up your Iaso instance as Oauth2 Clients. Client ID and Grant types must be :

- Client ID : What you want (Must be the same as your external credential name in Iaso)
- Grant Types : Authorization code

Redirect URIs is your iaso server followed by : `/api/dhis2/{your_dhis2_client_id}/login/`

For example : https://myiaso.com/api/dhis2/dhis2_client_id/login/

### 2 - Configure the OAuth2 connection in Iaso

In iaso you must set up your dhis2 server credentials.
To do so, go to `/admin` and setup as follows :

- Name: {your_dhis2_client_id} ( It must be exactly as it is in your DHIS2 client_id and DHIS2 Redirect URIs)
- Login: Your DHIS2 url (Ex : https://sandbox.dhis2.org/ )
- Password: The secret provided by DHIS2 when you created your OAuth2 client.
- Url: Your Iaso Url (Ex: https://myiaso.com/)

Don't forget the `/` at the end of the urls.

### Workflow for Single Sign On as a sequence diagram

```mermaid
sequenceDiagram
    autonumber
    Note right of Browser: user open url to login
    Browser->>DHIS2: GET /uaa/oauth/authorize<br>?client_id={your_dhis2_client_id}
    loop if not logged
        DHIS2->>Browser: Login screen
        Browser->>DHIS2: Enter credentials
        DHIS2->>Browser: Login ok
    end
    DHIS2 -->> Browser: 200 Authorize Iaso? Authorize/Deny
    Browser ->> DHIS2: POST /authorize
    DHIS2 -->> Browser: 303  redirect
    Browser ->> IASO: GET /api/dhis2/<dhis2_slug>/login/?code=
    IASO ->> DHIS2: POST /uaa/oauth/token/
    DHIS2 -->> IASO: access token
    IASO ->> DHIS2 : GET /api/me
    DHIS2 -->> IASO: credential info
    Note right of IASO: find matching IASO user
    Note right of IASO: Log in session
    IASO -->> Browser: 303 Redirect & set cookies
    Browser ->> IASO: Use iaso normally as logged user.
```

## Old browsers support

You can launch frontend dev server with `OLD_BROWSER=true npm run dev`
Vite will compile the frontend for old browsers as in prod when `OLD_BROWSER=true`.

## Vite dev and env variables

You can add your variables in your `.env` file to customise the Vite dev server and build output

```bash
VITE_HOST="IP_OR_DOMAIN"
VITE_PORT="3000"
VITE_PROTOCOL="http_OR_https"
VITE_OUT_DIR="hat/assets/frontend"
```

## Live Bluesquare components

It is possible to configure the project to load a version of Bluesquare components from a local git repository instead of the one installed from a package. This enabled to develop feature necessitating modification in the components code.

To do so:

- place the repository in the parent repository of Iaso `../bluesquare-components/`
- install the dependency for bluesquare-component by running npm install in its directory
- set the environment variable `LIVE_COMPONENTS=true`
- start your docker compose

```bash
cd ..
git clone git@github.com:BLSQ/bluesquare-components.git
cd  bluesquare-components
npm install
cd ../iaso
LIVE_COMPONENTS=true docker compose up
```

This way the page will reload automatically if you make a change to the bluesquare-components code.

This functionality also works if you launch the Vite dev server outside of Docker.

If you encounter any problem, first check that your repo is on the correct branch and the deps are up-to-date

## Customization

You can override default application title, logo and colors using the `.env` file and specify those variables:

```bash
THEME_PRIMARY_COLOR="<hexa_color>"
THEME_PRIMARY_BACKGROUND_COLOR="<hexa_color>"
THEME_SECONDARY_COLOR="<hexa_color>"
APP_TITLE="<app_title>"
FAVICON_PATH="<path_in_static_folder>"
LOGO_PATH="<path_in_static_folder>"
LOGIN_LOGO_PATH="<path_in_static_folder>"
SHOW_NAME_WITH_LOGO="<'yes' or 'no'>"
HIDE_BASIC_NAV_ITEMS="<'yes' or 'no'>"
```

> **note**
>
> Those settings are optional and are using a default value if nothing is provided

### Core transactional email previews (HTML)

Core invitation and forgot-password emails share a Django template layout. To **generate static HTML and plain-text files** for local layout checks (default output: `var/email-previews/`, ignored by git), run:

```bash
docker compose exec iaso ./manage.py render_core_email_previews
```

Useful options:

- `--only invite` or `--only reset` to render a subset
- `--output var/my-previews` to change the output directory (relative to the repository root)
- `--http-logo` to keep normal `http(s)` logo URLs; **by default** the logo is **embedded as a data URI** so images still load when you open the `.html` files from disk without a running server

Open the generated `.html` files in a browser. The same branding variables as above (`APP_TITLE`, `LOGO_PATH`, theme colours, `DEFAULT_FROM_EMAIL`, optional `USER_MANUAL_PATH`) apply.

## Superset Dashboard Integration

Iaso supports embedding [Superset](https://superset.apache.org/) dashboards for advanced analytics and reporting. To configure this integration, you need to set up the following environment variables:

```bash
SUPERSET_URL="https://your-superset-instance.com"
SUPERSET_ADMIN_USERNAME="admin_username"
SUPERSET_ADMIN_PASSWORD="admin_password"
```

These credentials must be for an **admin** user of your Superset instance, as they are used by `iaso/api/superset.py` to create guest tokens for dashboard embedding.

### Creating Embedded Superset Pages

Once the environment variables are configured, you can create embedded Superset dashboards through the Django admin interface (for the moment, setting it up via the `/dashboard/pages` is not fully supported yet):

1. Go to `/admin/iaso/page/` in your Iaso instance
2. Create a new Page with:
    - **Type**: "Superset dashboard"
    - **Superset dashboard ID**: The ID of the dashboard in your Superset instance
    - **Superset dashboard UI config**: Optional JSON configuration for UI customization (you can find examples [in the embedded SDK documentation](https://www.npmjs.com/package/@superset-ui/embedded-sdk))
    - **Slug**: A unique URL slug for accessing the embedded dashboard

The embedded dashboard will be accessible at `/pages/{your-slug}/` and will use guest token authentication for secure access.

## Captchas

Captchas are generated with [django-simple-captcha](https://github.com/mbi/django-simple-captcha/).
To generate a new captcha, you need to make a GET call to `/api/captcha/refresh/` with a specific header: `"x-requested-with": "XMLHttpRequest"`.
This will return the new captcha identifier, as well as a path to visualize it.


# Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md) for how to contribute, including the
required DCO sign-off on every commit.

If you are not using the Docker container for development, please ensure that
you are using the supported Python version on your local machine. At the time of
writing, the supported version is 3.9, but it's always a good idea to check the
system requirements section for the most up-to-date information.

## Code formatting

We have adopted ruff [](https://github.com/astral-sh/ruff) as our code
formatting tool. Line length is 120.

The easiest way to use it is to install the pre-commit hook:

1. Install the dev dependencies, which include pre-commit: `uv sync`
2. Execute `uv run pre-commit install` to install git hooks in your .git/ directory.

Another good way to have it working is to set it up in your code editor.
Pycharm, for example, has good support for this.

The pre-commit is not mandatory but Continuous Integration will check
if the formatting is respected!

## Tests and linting

For the Python backend, we use the Django builtin test framework. Tests can be executed with

```bash
docker compose exec iaso ./manage.py test
```

## Code reloading

In development the servers will reload when they detect a file
change, either in Python or Javascript. If you need reloading for the bluesquare-components code, see the "Live Bluesquare Components" section.

## Troubleshooting

If you need to restart everything

```bash
docker compose stop && docker compose start
```

If you encounter problems, you can try to rebuild everything from
scratch.

```bash
# kill containers
docker compose kill
# remove `iaso` container
docker compose rm -f iaso
# build containers
docker compose build
# start-up containers
docker compose up
```

## SASS & SCSS

Scss files are only used to generate the style of the DJango Templates.
It is no longer part of the main IASO frontend app.
While editing scss files you have to compile it manually with the command:

- Inside docker: `docker compose exec iaso ./manage.py compile_index_scss`
- Outside docker (virtualenv activated): `python manage.py compile_index_scss`

The custom `compile_index_scss` management command compiles `iaso/static/css/index.scss` into
`iaso/static/css/index.css` using `libsass` (see `pyproject.toml`).
If you don't compile it, changes will not be reflected while deploying as we only use css file in production.

## Jupyter Notebook

To run a Jupyter Notebook, just copy the env variable from runaisasdev.sh, activate the virtualenv and run

```{.sourceCode .bash}
python manage.py shell_plus --notebook
```

# Deployment in Production

## Docker Compose

You will need to populate at least these environment variables with your own values in a `.env` file:

```bash
# PostgreSQL Database connection details
RDS_DB_NAME=
RDS_HOSTNAME=
RDS_PASSWORD=
RDS_USERNAME=
DB_READONLY_PASSWORD=
DB_READONLY_USERNAME=
# Used for encryption and authorisation
ENCRYPTED_TEXT_FIELD_KEY=
SECRET_KEY=
# Old secret key(s) kept valid for signature verification while rotating SECRET_KEY
# (comma separated). See "Rotating SECRET_KEY" below.
SECRET_KEY_FALLBACKS=

# To interact with Enketo/ODK
ENKETO_API_TOKEN=
ENKETO_SIGNING_SECRET=
# Docker image tag (defaults to "develop" if not set)
PROD_IMAGE_TAG=
```

Docker Compose automatically reads a `.env` file in the project root, so no `source` command is needed.

Alternatively, you can uncomment the `env_file:` section in `docker-compose.prod.yml` to pass the variables directly to the container.

Note: for production deployments you need an external PostgreSQL database. The `db` service in the compose file is only intended for local development. Make sure your `RDS_*` variables point to your production database.

Proceed to run docker compose on your server:

```bash
docker compose -f docker-compose.prod.yml up
```

This will pull the necessary containers (iaso & nginx) and spin up the service at port 80.

### Rotating SECRET_KEY

`SECRET_KEY` signs sessions, password reset tokens and other signed data. Changing it
naively logs every user out and invalidates outstanding tokens. To rotate it gracefully,
use `SECRET_KEY_FALLBACKS`, which lists old keys Django still uses to *verify* (but not
*sign*) signatures:

1. Move the current `SECRET_KEY` value into `SECRET_KEY_FALLBACKS` (comma separated if
   several old keys are kept).
2. Set `SECRET_KEY` to the new value. It should be:
  - randomly generated
  - at least 32 characters long, but preferably at least 64 characters (< 32 characters will raise warnings)
3. Deploy. Existing sessions and tokens keep working because they are validated against
   the fallback key, while new data is signed with the new key.
4. Once the oldest signed data has expired (e.g. past `SESSION_COOKIE_AGE` /
   `PASSWORD_RESET_TIMEOUT`), remove the old key from `SECRET_KEY_FALLBACKS`.


## Building locally

The production image uses a multi-stage Dockerfile at `docker/prod/Dockerfile`.

Log in to Docker Hub first:

```bash
docker login
```

Build and push:

```bash
docker build -f ./docker/prod/Dockerfile -t blsq/iaso:latest --push .
```

To tag a specific version instead of `latest`:

```bash
docker build -f ./docker/prod/Dockerfile -t blsq/iaso:your-tag-here --push .
```

Build locally only (no push):

```bash
docker build -f ./docker/prod/Dockerfile -t blsq/iaso:latest .
```


## System requirements

Recommended:

- Linux System X86_64 system
- Latest Ubuntu LTS Server (> 20.04)
- 16 GB ram
- 4 Threads @ 3 Ghz
- Docker

External service dependencies:

- PostgreSQL Server ≥ 16
- Enketo > 4.0
- Access to an SMTP server to send e-mail.

Currently supported version of Python is 3.9.

Frontend: Node.js **22.23.4** and npm **11.19.0** (see `.nvmrc` / `package.json` `engines`; required for `npm ci` with the versioned lockfile).

The PostgreSQL database server and Enketo server can both be deployed in Docker on the same physical machine, it is advised to double the recommended values in that case.

Each of these services have their own requirements, that are available on their own documentation.

## Area of notice for configuration

### E-mails

The reset e-mail functionality use django builtin site framework to generate
the url. When setting a new server, got to the admin and modify the example.com
site to point to your server url.
You can do so at `/admin/sites/site/1/change/`

Some part of the code use DNS_DOMAIN environment variable, please fill it
with the same value.

Please also check the `# Email configuration` section in settings.py and check
everything is set correctly. Notably the sending address. See the
[sending email](https://docs.djangoproject.com/en/4.1/topics/email/) section
in the Django documentation for the possible backends and tweak.

# Deployment on AWS Elastic Beanstalk

see [AWS-Deployment.md](docs%2FAWS-Deployment.md)

## Testing S3 uploads in development

If you need to test s3 storage in development, you have to:

1.  Set the AWS_STORAGE_BUCKET_NAME env variable to a bucket created
    for such tests
2.  Set the AWS_ACCESS_KEY_ID and AWS_SECRET_ACCESS_KEY env
    variables appropriately
3.  Set the USE_S3 env variable to 'true'

These are actually exactly the same steps we use on AWS.

### Testing prod js assets in development

During local development, by default, the Javascript and CSS will be loaded from
a Vite dev server with live reloading of the code. To locally test the compiled
version as it is in production (minified with the same build options),
launch docker compose with `TEST_PROD=true` set.

e.g. `TEST_PROD=true docker compose up`

This can be useful to reproduce production-only bugs. Also test with this
configuration when you change `hat/vite.config.ts`.

Alternatively outside Docker:

1. `npm run build:prod`
2. Django with `TEST_PROD=true`, e.g. `TEST_PROD=true python manage.py runserver`

# Background tasks & worker

Iaso queues certain functions (tasks) for later execution, so they can run outside an HTTP request. This is used for functions that take a long time to execute, so they're not canceled in the middle by a timeout of a connection closed.
Examples include: bulk import, modifications or export of OrgUnits.
These functions are marked by the decorator `@task_decorator`. When called, they get added to a Queue and get executed by a worker.

In local development, you can run a worker by using the command:

```
docker compose run iaso manage tasks_worker
```

Alternatively, you can call the url `tasks/run_all` which will run all the pending tasks in queue.

If you want to develop a new background task, the endpoint `/api/copy_version/` is a good example of how to create a task and to plug it to the api.

To call a function with the `@task_decorator`, you need to pass it a `User` object, in addition to the other function's arguments. The user argument represents the user that is launching the task. At execution time the task will receive a `iaso.models.Task` instance as an argument that can be used to report progress. It's
mandatory for the function to call `task.report_success()` at the end of a successful execution to mark its proper completion.

We have two background workers mechanisms: a postgres backed one, and a SQS backed one. You can choose which one to use with the `BACKGROUND_TASK_SERVICE` environment variable, use either `SQS` or `POSTGRES` (it defaults to `SQS` in production).

## AWS SQS

The logic is based on a fork of the library [django-beanstalk-worker](https://pypi.org/project/django-beanstalk-worker/) from tolomea, please consult its doc for reference.

In production on AWS, we use Elastic Beanstalk workers which use a SQS queue. They use the SQS queue for enqueuing and persisting the tasks, but rely on the Elastic Beanstalk Worker environment to poll from that queue and push it to the webapp, at `tasks/task`. [AWS Elastic Beanstalk Worker docs](https://docs.aws.amazon.com/elasticbeanstalk/latest/dg/using-features-managing-env-tiers.html#worker-daemon)

## Postgres

This is the one you get when running locally with `docker compose run iaso manage tasks_worker`. Instead of enqueuing the tasks to SQS, we enqueue them to our postgres server.

Our `tasks_worker` process (which runs indefinitely) will listen for new tasks and run them when it gets notified (using PostgreSQL NOTIFY/LISTEN features).

# Plugins

The Iaso application can be extended with "plugins". Enhancing Iaso with a plugin is done by adding a subfolder with your plugin's name in the folder `plugins`. Then add the following line to your root `.env`:

```python
PLUGINS=your_plugin # your plugin folder's name
```

Ideally, plugins are managed in a separate Git repo and are added to the `plugins` folder upon deploy.

Basic plugins exist of one Django app and are simply appended to the `INSTALLED_APPS` in `settings.py` based on their folder name. You can find an example of such a basic plugin in the `plugins/test/` folder.

For more customization, you can add a `plugin_settings.py` file in the root of your plugin. This allows you to add multiple Django apps, as well as inject constants and more into the `settings.py` file of your Iaso deployment. For an example of such a more advanced plugin, we refer to the file `plugins/plugin_settings.py.example`.
