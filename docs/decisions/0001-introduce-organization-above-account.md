# Introduce an Organization Above Account

* Status: proposed
* Date: 2026-11-30
* Design: [Organizations — Architecture & Design](https://claude.ai/artifact/XxkXVdmecu7i85hTFnQocK)
* Epic: [IA-5728](https://bluesquare.atlassian.net/browse/IA-5728)

## Context and Problem Statement

The account is IASO's only tenant. Each account owns its own copy of everything:

* Geography: data sources, versions, org units, org-unit types and groups, through its projects and `default_version`.
* Base data: OpenHEXA layers (`MetricType` + `MetricValue`) imported per account.
* Configuration: Anthropic API key, OpenHEXA workspace, password policy, modules, feature flags and custom translations.
* Users: a person in several accounts has one Django user per account (`TenantUser`).

SNT needs several isolated planning spaces (workspaces) on one country setup. Today a second account duplicates the whole country setup: the pyramid, millions of metric values and the configuration. How do we give a team its own isolated space without duplicating the data it shares with other teams?

## Decision Drivers

* Teams must plan in isolation, with no data leaking between workspaces.
* Pyramids and base data must be stored once and shared.
* Configuration shared by a country setup must be set once.
* Existing accounts and users must keep working as today, and the change must ship in small, non-breaking steps.
* Reuse what IASO already isolates well (permissions, roles, account switch) instead of building a second boundary.

## Considered Options

* Workspaces inside an account
* Organization above Account
* Separate accounts, as today

## Decision Outcome

Chosen option: "Organization above Account", because the account is already a complete tenant with isolation, permissions, roles and switching. Adding a level above it removes the duplication without building a new isolation boundary into every model.

The main points:

* **Model.** `iaso.Organization` lives in IASO core. Every account belongs to exactly one organization through a required `Account.organization` FK. An account without an organization is not allowed.
* **Geography.** Data sources and org-unit types belong to the organization. An organization can own several pyramids, and each account picks the version it uses through `default_version`. Org units are edited from any account of the organization with today's permissions. Pyramids are never attached directly to an account.
* **Base data.** OpenHEXA layers belong to the organization through a nullable `MetricType.organization`, with `account` null for organization layers. Only organization admins can manage them.
* **Configuration.**
  * Move to the organization: the Anthropic API key, OpenHEXA workspace and password policy. Readers go through a helper that falls back to the account during the transition.
  * Stay per account: modules, feature flags and custom translations.
* **SNT settings.** `ImpactProviderConfig` becomes one per organization. The default population is copied into each account first and moved to the organization later.
* **Users.** Keep one Django user per person per account (`TenantUser`). A single user per person in the organization is a later, separate design.
* **Organization admins.** Superusers manage organizations in Django admin at first. Dedicated organization users and permissions come later.
* **Account names.** Account names become unique per organization instead of globally.
* **Migration.** Each existing account gets an organization that reproduces its setup. No planning data moves.
  * A production check on 2026-11-27 found no data source shared between accounts.
  * Accounts that hold org units of the same org-unit type share one organization: DI-Niger with niger, and IHP with Riposte.
  * The `trash` account is never grouped.
  * Orphan sources and types keep a null organization during phase A, then move to an "Unassigned" organization so that the organization can be required.
* **Rollout.** Expand and contract:
  * Phase A adds the model, nullable FKs, a backfill, write-path fixes and read helpers, without breaking anything.
  * Phase B switches one contract per PR, then drops the old fields in a later deploy.
  * Phase C builds workspace creation, switching and duplication on top.

Sharing planning data between accounts of an organization is out of scope for this decision.

### Positive Consequences

* Pyramids, base layers and shared configuration are stored and set once per organization.
* Workspace isolation reuses the account boundary, so existing permissions, roles and filters keep working.
* A new workspace is a new account in the organization, so it can be created empty or as a copy in minutes.
* Non-SNT accounts see no behaviour change: each one is alone in its organization.

### Negative Consequences

* This IASO core change touches every account, not only SNT ones.
* Several geography write paths assume one account per source. They must be fixed before any source is shared, otherwise one account can unlink another account's pyramid. Examples: `projects.set(clear=True)` on data sources, `projects.first().account` in the DHIS2 and GeoPackage importers, and account deletion.
* An org-unit edit in one workspace changes it for every workspace of the organization. Change requests, reference instances and validation status remain shared.
* About 40 configuration readers move behind a helper.
* A person still appears once per workspace in user lists, counts and audit logs until the single-user design lands.
* Making account names unique per organization can collide with `TenantUser` usernames (`<username>_<account>`). This must be resolved before that constraint changes.

## Pros and Cons of the Options

### Workspaces inside an account

Add a `Workspace` model inside the account and scope every SNT model to it. The account keeps owning the pyramid and the configuration.

* Good, because no change to IASO core outside SNT.
* Good, because the pyramid and base data are shared within the account for free.
* Bad, because it builds a second isolation boundary: every SNT model, query, permission and filter must become workspace-aware.
* Bad, because roles, permissions and switching must be rebuilt per workspace, while the account already provides them.
* Bad, because isolation bugs leak data between workspaces of the same account.

### Organization above Account

Add an `Organization` that owns what its accounts share. Each account is a workspace.

* Good, because it reuses the account as a proven tenant boundary.
* Good, because data shared across workspaces is explicit: it is whatever the organization owns.
* Good, because it can roll out in small, non-breaking steps with expand and contract.
* Bad, because it changes IASO core and needs a migration of every account.
* Bad, because write paths that assume one account per source must be found and fixed first.
* Bad, because users keep one Django user per workspace for now.

### Separate accounts, as today

Create a new account per workspace and duplicate the setup.

* Good, because no development is needed.
* Bad, because it duplicates the pyramid, millions of metric values and the configuration for every workspace.
* Bad, because copies drift: a pyramid fix or a configuration change must be repeated in every account.
* Bad, because creating a workspace means a full country setup.
