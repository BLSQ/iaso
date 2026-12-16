# django-allauth 0.54.0 → 65.14.3 upgrade

Findings from the django-allauth release notes between 0.54.0 (March 2023) and 65.14.3 (February 2026), checked against
Iaso as of `develop` (`4f7f765e5d`, Python 3.9, Django 4.2).

- **Scope**: vanilla Iaso, including the `wfp_auth` plugin (tracked in this repository).
- **Sources**: the [ChangeLog](https://github.com/pennersr/django-allauth/blob/65.14.3/ChangeLog.rst) for 2025–2026
  releases, and the yearly release notes for older ones:
  [2023](https://github.com/pennersr/django-allauth/blob/65.14.3/docs/release-notes/2023.rst),
  [2024](https://github.com/pennersr/django-allauth/blob/65.14.3/docs/release-notes/2024.rst).
- **Verification**: each item was checked against the 65.14.3 wheel and sdist from PyPI (not installed in the project
  venv). The test suite was not run.

## 0. Target version

The previous version of this plan targeted **65.23.0**. That release can't be installed on Iaso today:

| allauth | `requires-python` |
|---|---|
| ≤ 65.14.3 | `>=3.8` |
| 65.15.0 → 65.19.7 | `>=3.10` |
| 65.20.0 → 65.23.1 | `>=3.11` |

Iaso is pinned to `requires-python = ">=3.9,<3.10"` (xlrd constraint, see `pyproject.toml`). **65.14.3 is the last
release installable on Python 3.9**, and it is the target of this plan. Its other requirements are already met:
`Django>=4.2.16` (installed: 4.2.30) and `asgiref>=3.8.1` (installed: 3.11.1).

The next step (65.15 → 65.23) belongs after the Python upgrade, see the end of this document.

## Before the upgrade: tests for the current SSO behaviour

To be done **before** touching allauth, in a separate PR on allauth 0.54, so the upgrade (and the refactor in section
2) is checked against the behaviour they must keep.

**Why**: every successful-login test in `hat/tests/test_sso_auth.py` and `plugins/wfp_auth/tests/test_auth.py` goes
through the **mobile `/token/` endpoints**, with `requests.get` patched. The **web login** is only tested on its cancel
and error branches: no test sends a `code` to the callback, so nothing covers the token exchange, PKCE, `state`,
`perform_login` or the resulting session. That is the part the upgrade breaks (items 2, 3, 4, 6, 7).

**How**:

- Mock HTTP with **`responses`** (already a dev dependency, 0.24.1) instead of `patch("requests.get")`. It intercepts
  at the transport level, so the same tests keep working when the code moves to allauth's
  `get_adapter().get_requests_session()` (section 2). The token exchange is a POST (`requests.request` in 0.54), which
  `patch("requests.get")` never covered.
- Web tests drive the real flow: `POST` the login view, read `state` and `code_challenge` from the `Location` header,
  then `GET` the callback with a `code` and that `state`. Asserting on the **token POST body** (`code_verifier` hashing
  to `code_challenge`) catches item 6, which the local mock IdP (`navikt/mock-oauth2-server`) can't: it accepts a
  missing verifier.
- Each successful login ends with an **authenticated request** (`GET /api/profiles/me/` → 200), not only DB
  assertions: that is what reveals the first-login bug below.

**Bug found while testing locally (2026-12-15)**: on a **new user's first web SSO login** (WHO and WFP), the user is
logged out on the next request and sent back to `/login/`. `user.set_unusable_password()` is never saved
(`hat/sso_views.py:227-229`, `plugins/wfp_auth/views.py:157-159`): the session auth hash stored at login comes from the
in-memory password (`!…`), the database still has `''`, so Django flushes the session on the next request. Second logins
work (existing `SocialAccount`, no password change). Mobile `/token/` logins aren't affected. Fix it in this PR
(`user.save(update_fields=["password"])`), since test 2 below fails without it.

**Bug found while writing the tests**: a failed token exchange (expired or reused `code`, for example when the user
refreshes the callback page) returns a **500** instead of the error page. Both callbacks catch
`oauthlib.oauth2.OAuth2Error`, but allauth's OAuth2 client raises its own
`allauth.socialaccount.providers.oauth2.client.OAuth2Error` (same import path in 0.54 and 65.14.3). Fixed in this PR by
importing allauth's class (test 7).

### Tests to add

Web login (new test classes, one per provider, same scenarios unless noted):

| # | Scenario | Expected (current behaviour) |
|---|---|---|
| 1 | `POST` the login view | 302 to the provider's `authorize` URL with `client_id`, `redirect_uri` (Iaso callback), `scope`, `state`, `code_challenge`, `code_challenge_method=S256` |
| 2 | Full login, **new user** | Callback 302 to `/`. User (username = email, names), `Profile` in the configured account, `SocialAccount` created. Token POST has `code`, `redirect_uri`, `code_verifier` matching the challenge, the client secret for WHO and none for WFP. **Then `GET /api/profiles/me/` → 200** (fails today: bug above) |
| 3 | Full login, **existing user with the same email** in the account | No new user, `SocialAccount` linked to the existing user, API → 200 |
| 4 | Full login, **returning user** (existing `SocialAccount`) | `extra_data` refreshed, no new user or `SocialAccount`, API → 200 |
| 5 | No `app_id` on the web flow | Account from `SSO_WHO_ACCOUNT` / `WFP_AUTH_ACCOUNT`. WFP: uid **not** prefixed with `<app_id>_` |
| 6 | Mixed-case `sub` | Stored `uid` lowercased |
| 7 | Token endpoint returns an error (400) | Error page, nothing created |
| 8 | Userinfo returns 401 | Error page, nothing created |
| 9 | WHO only: token for another app or tenant | Error page, nothing created |
| 10 | WHO only: several users with the email | Error page, nothing created |

`state` isn't checked by the current callbacks (copied 0.54 code). Add the "tampered `state` is rejected" test in the
upgrade PR, where it becomes true.

Mobile `/token/` gaps (existing test files):

| # | Provider | Scenario | Expected |
|---|---|---|---|
| 11 | WHO | Returning user (existing `SocialAccount`) | 200, `extra_data` refreshed, JWT for that user |
| 12 | WHO | Username taken in **another** account | Converted to a tenant user (same as WFP's `test_complete_login_ok_with_existing_username`) |
| 13 | WHO | Username taken in the **same** account, other email | 409 (same as WFP's `test_complete_login_fail`) |
| 14 | WFP | Existing user with the same email in the account | Linked, no new user |
| 15 | WFP | Several users with the email in the account | Record the current behaviour (links the first one). Changes if question 4 aligns WFP with WHO |
| 16 | WFP | Unknown `app_id`, missing token | Record the current responses |

Login page and notifications:

| # | Scenario | Expected |
|---|---|---|
| 17 | `/login/` with WHO and / or WFP configured, and with none | One button per provider, posting to `who_login` / `wfp_login`. Covers `_sso_providers()` (item 1) |
| 18 | Same with password logins disabled (`disabled_password_login.html`) | Same buttons |
| 19 | New user with `email_recipients_new_account` / `EMAIL_RECIPIENTS_NEW_ACCOUNT` set, and unset | One email per recipient in `mail.outbox`; none (and a warning) when unset |

**Status (2026-12-15)**: written and passing on 0.54, with both fixes above.

| Tests | File |
|---|---|
| WHO web login 1–4, 6–10 (5 is checked inside 2) | `hat/tests/test_sso_web_login.py` (`SSOWebLoginTestCase`) |
| WHO login pages 17–18 | `hat/tests/test_sso_web_login.py` (`SSOLoginPageTestCase`), with the `hat/tests/urls_login.py` URLconf |
| WFP web login 1–4, 6–8, WFP login page 17 | `plugins/wfp_auth/tests/test_web_login.py` |
| WHO mobile 11–13, WHO emails 19 | `hat/tests/test_sso_auth.py` |
| WFP mobile 14–16, WFP emails 19 | `plugins/wfp_auth/tests/test_auth.py` |

Run them like CI (`PLUGINS=wfp,wfp_auth`). Locally, blank the SSO variables of a `.env` set up for the mock IdP:
with `WFP_AUTH_CLIENT_ID` set, `plugins.wfp_auth` is installed twice (settings + `PLUGINS`) and Django refuses to
start.

```bash
SSO_WHO_CLIENT_ID= WFP_AUTH_CLIENT_ID= PLUGINS=wfp,wfp_auth .venv/bin/python manage.py test \
  hat.tests plugins.wfp_auth.tests --noinput
```

**Local manual testing** (same PR): `docker/docker-compose-sso.yml` runs the mock IdP on `localhost:8090`, and the
provider URLs are overridable by env vars (`SSO_WHO_{AUTHORIZE,TOKEN,USERINFO}_URL`,
`WFP_AUTH_{AUTHORIZE,TOKEN,USERINFO}_URL`, defaulting to the real servers). Setup in README.md, "Local SSO". Use it
before and after the upgrade to compare the logins by hand.

All of them must pass on 0.54 **before** the upgrade starts.

## 1. Breaking changes to fix

Ordered by impact. Items 1 to 7 crash or break SSO login.

| # | Change (version) | Where in Iaso | Effect | Fix |
|---|---|---|---|---|
| 1 | `providers.registry.get_list()` removed (0.55) | `hat/urls.py:35` (`_sso_providers`, used by the login page) and `hat/urls.py:135` (WFP URL patterns) | `AttributeError` when rendering the login page and building the WFP URLs | `registry.get_class_list()` returns provider **classes** (`cls.id`, `cls.get_package()`). For instances in the login page: `get_adapter().list_providers(request)` |
| 2 | `provider.get_app(request)` removed (0.55) | `hat/sso_views.py:244`, `plugins/wfp_auth/views.py:177` | `AttributeError` in the SSO callback | `provider.app` |
| 3 | `get_client()` moved from the view to the adapter | `hat/sso_views.py:245`, `plugins/wfp_auth/views.py:178` (`self.get_client(...)`) | `AttributeError` in the SSO callback | `self.adapter.get_client(request, app)` |
| 4 | `BaseLoginView.login()` removed, `dispatch()` now uses `respond_to_login_on_get()` + `provider.redirect_from_request()` | `SSOLoginView.dispatch` (`hat/sso_views.py:41-45`) calls `self.login(...)` | The WHO SSO login button crashes | Remove `SSOLoginView` and set `SOCIALACCOUNT_LOGIN_ON_GET = True` (see section 2) |
| 5 | OAuth2 providers must declare `oauth2_adapter_class`: `OAuth2Provider.get_oauth2_adapter()` raises `ImproperlyConfigured` without it | Dynamic providers built in `hat/provider.py` don't set it | WHO login can't redirect to Entra | Add `"oauth2_adapter_class": get_adapter_class(provider_id)` to the dynamic class (watch for a circular import between `provider.py` and `sso_views.py`). `WFPProvider` inherits it from `Auth0Provider` |
| 6 | **The PKCE verifier and `state` are now stored in the stashed login state** (`statekit`) and passed explicitly: `get_access_token_data(..., pkce_code_verifier=state["pkce_code_verifier"])` | `SSOCallbackView` / `WFPCallbackView` are copies of the 0.54 callback: they never unstash the state, so they send no verifier | **The token exchange fails** for WHO and WFP (both use PKCE). The `state` parameter is never checked either (login CSRF protection) | Reuse `OAuth2CallbackView._get_state()`, or better, subclass `OAuth2CallbackView` (see section 2) |
| 7 | `render_authentication_error(request, provider, ...)` expects a **`Provider` instance** (passed to `on_authentication_error` and the templates) | `hat/sso_views.py:243, 266`, `plugins/wfp_auth/views.py:176, 197` pass `self.adapter.provider_id` (a string) | Error pages and adapter hooks receive a string instead of a provider | Pass `self.adapter.get_provider()` |
| 8 | **`AccountMiddleware` required** (0.56): `allauth.account.middleware.AccountMiddleware` | Not in `MIDDLEWARE` (`hat/settings.py:288-317`) | allauth raises `ImproperlyConfigured` at startup when it is missing | Add it after `AuthenticationMiddleware` and `MessageMiddleware` |
| 9 | Social login requires the `socialaccount` extra (0.62). In 65.14.3 the extra pins **`pyjwt[crypto]>=2.0,<3`**, `oauthlib>=3.3.0,<4`, `requests>=2,<3` | `pyproject.toml` pins `django-allauth==0.54.0` and `pyjwt==1.7.1` | Unsupported combination: anything in allauth verifying JWTs can fail | Use `django-allauth[socialaccount]==65.14.3` and bump `pyjwt` to 2.x. **This pulls the pyjwt 2 upgrade into this PR**, but its impact is small, see below. `oauthlib` 3.3.1 and `requests` 2.31 already match |
| 10 | Templates refactored (0.58): all allauth templates now extend `allauth/layouts/*` (`socialaccount/authentication_error.html` → `socialaccount/base_entrance.html` → `allauth/layouts/entrance.html` → `allauth/layouts/base.html`) | `hat/templates/account/base.html` (added by `eb26cb28ea` for the SSO error page) is **no longer used** | The SSO error page renders allauth's default layout. No crash: its links use `{% url … as x %}` | Override **`allauth/layouts/base.html`** instead and delete `hat/templates/account/base.html`. The regression test `test_web_callback_error_page_renders_without_crashing` (`hat/tests/test_sso_auth.py:386`) still applies |
| 11 | Redirect validation: `is_safe_url()` now trusts every host matching `ALLOWED_HOSTS`, with wildcard support (`validate_host`). 0.54 only accepted relative URLs. allauth only stops trusting `"*"` in 65.19.5 | Iaso sets `ALLOWED_HOSTS = ["*"]` (`hat/settings.py:149`). Both callbacks also pass `redirect_url=request.GET.get("next", "/")` to `perform_login`, which doesn't validate an explicit `redirect_url` | With 65.14.3, a `next` pointing to any host passes allauth's check: **an open redirect on SSO login** once the flow goes through allauth's `next` handling (section 2 refactor). The current callbacks are already unvalidated | Override `is_safe_url()` in a custom `DefaultAccountAdapter` (`ACCOUNT_ADAPTER`) to only accept relative URLs / the request host, and validate the `next` the callbacks pass with it. The mobile `/token/` endpoints aren't affected |
| 12 | Data migrations: `EmailAddress` unique constraint becomes `(email, verified=True)` (0.55), `SocialAccount.extra_data` becomes a real `JSONField` (0.58), existing emails are lowercased and indexes rebuilt (0.60 / 0.63), **one primary email per user**: fixup + `unique_primary_email` constraint (`account` 0008 / 0009), new `SocialApp.provider_id` / `settings` fields and nullable `SocialToken.app` (`socialaccount` 0004 / 0005) | Tables `account_emailaddress`, `socialaccount_socialaccount`, `socialaccount_socialapp`, `socialaccount_socialtoken`. Migrations: `account` 0003 → 0009, `socialaccount` 0004 → 0006 | Migrations run during deployment | Run them on a production copy first. Check for emails differing only by case and for users with several primary emails in `account_emailaddress`, and for non-JSON `extra_data` rows |

**pyjwt 2 (item 9)**: no runtime code imports `jwt`. The only usages are tests (`iaso/test.py`,
`iaso/tests/auth/test_tokens.py`, `iaso/tests/api/test_token.py`, `iaso/tests/api/test_blacklisted_access_token.py`,
`plugins/wfp_auth/tests/test_auth.py`), and they are already pyjwt 2 compatible: `jwt.decode()` always passes
`algorithms`, and `AuthTokenTestCaseMixin.sign()` handles both `bytes` and `str`. The other dependents accept pyjwt 2:
`djangorestframework-simplejwt` 5.3.1 (`<3`) and `openhexa-toolbox` (unpinned).

**Checked, not affecting Iaso**:

- Removed providers (Azure, Keycloak, CERN, Persona, OAuth1 LinkedIn / Bitbucket, AngelList). WFP's Auth0 provider still
  exists.
- Deprecated `ACCOUNT_*` settings (`ACCOUNT_AUTHENTICATION_METHOD`, `ACCOUNT_EMAIL_REQUIRED`… in 65.4 / 65.5): only
  `ACCOUNT_EMAIL_VERIFICATION` is set, and it's unchanged.
- Rate limit `X-Forwarded-For` distrust (65.14.2): Iaso doesn't use allauth's login views, and
  `allauth.account.auth_backends.AuthenticationBackend` (still in `AUTHENTICATION_BACKENDS`) doesn't rate limit.
- OpenID Connect `extra_data` restructuring (65.11) and Okta / NetIQ `uid` switch (65.13): those providers aren't used.
- Headless requires the `headless` extra (65.13): headless isn't used.
- `oauthlib>=4` (65.19.6), state bound to the provider and `SocialLogin.stash_state()` removal (65.20), `ModelBackend`
  note (65.19.4): after 65.14.3, not in this upgrade.

## 2. Iaso code that allauth now covers

| Iaso code | Replacement | Gain |
|---|---|---|
| `SSOLoginView` (skips the intermediate confirmation page) | `SOCIALACCOUNT_LOGIN_ON_GET = True` | One setting instead of an override, which is broken anyway (item 4) |
| Custom `dispatch()` of `SSOCallbackView` / `WFPCallbackView` | Subclass `OAuth2CallbackView`. Move Iaso's user lookup and creation (tenant users, profile, new account email) into a `DefaultSocialAccountAdapter` subclass: `pre_social_login`, `populate_user`, `save_user` | State check, PKCE and error handling for free. Fixes items 2, 3, 6 and 7 for good, instead of patching copied code. `authenticate_by_email` only arrives in 65.17, so the email matching stays in `pre_social_login` |
| `requests.get(self.profile_url, ...)` **without timeout** (`complete_login`, `hat/sso_views.py:173` and `plugins/wfp_auth/views.py:117`) | `get_adapter().get_requests_session()` | 5 s timeout by default (`SOCIALACCOUNT_REQUESTS_TIMEOUT`), sessions disposed of after use (65.14) |
| `hat/provider.py` dynamic provider factory and `SSOBaseAdapter`, including `decode_jwt_claims()` which reads the token **without verifying its signature** and checks `appid` / `tid` manually | allauth's `openid_connect` provider configured through `APPS` in the settings, with per-app PKCE (65.2), scope (65.1), `uid_field` (65.14) and `fetch_userinfo` (65.11). Or the `microsoft` provider with a per-app tenant (0.57) | Signed ID tokens verified (signature, `aud`, `iss`) instead of manual checks. Removes most of `provider.py` and the adapter factory. Bigger refactor, and the mobile `/token/` endpoint (simplejwt) stays custom. `openid_configuration_overrides` (65.20) isn't available yet |
| `hat/templates/account/base.html` | Override `allauth/layouts/base.html` | The single override point documented by allauth (0.58) |
| `CODE_CHALLENGE = generate_pkce()` (`hat/settings.py:859`) and `plugins/wfp/wfp_pkce_generator.py` | Nothing to replace: **`CODE_CHALLENGE` isn't read anywhere**. allauth generates a PKCE pair for each login (`OAUTH_PKCE_ENABLED`) | Remove both, along with the settings import from `plugins.wfp` (`hat/settings.py:34`) |

**Still needed**: the `socialaccount_login_cancelled` URL in `hat/urls.py`. allauth still reverses this name when a login
is cancelled (`socialaccount/helpers.py:48`). It could only be dropped by overriding `on_authentication_error` in the
adapter.

**Test impact of the `OAuth2CallbackView` refactor**: allauth's callback checks `state` before looking at `error`. A
callback without a stashed state (`/polio/login/callback/?error=access_denied`, as in
`test_web_callback_cancelled_login_does_not_crash`, `hat/tests/test_sso_auth.py:370`) renders the generic error page
instead of redirecting to `socialaccount_login_cancelled`. The test has to stash a state first (go through the login
view, or call `statekit.stash_state`).

## 3. New features worth considering

Limited to what 65.14.3 ships.

| Feature | Since | Relevance for Iaso |
|---|---|---|
| **Built-in MFA**: TOTP, recovery codes, WebAuthn / passkeys, "trust this browser" | 0.56 / 64.0 / 65.6 | Strongest candidate, for admin and staff accounts. Requires using allauth's login flow, while Iaso has its own `LoginView` + axes: real work |
| **Headless API**, including the "provider token" flow and a JWT token strategy (HS256 configurable in 65.14) | 0.63 / 65.13 | Could eventually replace the custom mobile `/token/` endpoints, if the mobile app can use allauth tokens instead of simplejwt. Needs the `headless` extra |
| **allauth as an OpenID Connect provider (IdP)**: DRF integration, device grant, RP-initiated logout, JWT access tokens | 65.9 → 65.14 | Overlaps with `django-oauth-toolkit`, used for MCP OAuth. DCR, CIMD and token introspection, which MCP clients need, only arrive after 65.14: not a replacement yet |
| User sessions app (list and end sessions) | 0.59 | User-facing security feature |
| Security email notifications ("your password was changed"…) | 0.61 | Low effort if allauth's flows are adopted |
| Audit signal `authentication_step_completed` | 65.10 | Feed an audit log |
| `secure_admin_login()`: allauth rate limits / MFA for the Django admin | 0.63.1 | Overlaps with axes, only useful together with MFA |
| Support for Django's `LoginRequiredMiddleware` | 65.0 | Only relevant after Django 5.1 (see `DJANGO_52_CHANGES.md`) |

Not available at 65.14.3: OpenID Connect back-channel logout (65.23), code rejection signals (65.16),
`authenticate_by_email` (65.17).

## Impact on the upgrade plan

- **Tests first**: the tests from "Before the upgrade" (plus the first-login fix) go in their own PR, merged before
  the upgrade PR.
- **allauth and pyjwt 2 can't be separated** because of item 9, but the pyjwt part is now a version bump: Iaso's own
  pyjwt calls are tests only and already compatible. No oauthlib upgrade is needed.
- **Two allauth steps**: 0.54 → 65.14.3 now (this plan), then 65.14.3 → latest after the Python ≥ 3.11 upgrade. That
  second step must re-check: redirect validation ignoring `ALLOWED_HOSTS = ["*"]` (65.19.5), state bound to the
  provider (65.20), `oauthlib>=4` with the `socialaccount` extra (65.19.6, check `django-oauth-toolkit` 2.4 /
  3 compatibility), and the 65.15 → 65.23 release notes.
- For SSO, two options:
  - **Quickest working state**: fix items 1 to 8, 10 and 11 directly in the existing views.
  - **Cleaner**: the `OAuth2CallbackView` + social account adapter refactor from section 2, which fixes the same items
    and removes the copied allauth code.
- Either way, **test a real WHO and WFP login on staging**: the unit tests in `hat/tests/test_sso_auth.py` and
  `plugins/wfp_auth/tests/test_auth.py` don't go through the PKCE / state exchange, so they can pass while real logins
  fail.

## Changes from the previous version of this plan

- Target moved from 65.23.0 to **65.14.3** (Python 3.9). Items and features that only exist after 65.14.3 were removed or
  moved to "later": provider-bound state (65.20), `oauthlib>=4` (65.19.6), `authenticate_by_email` (65.17),
  `openid_configuration_overrides` (65.20), OIDC back-channel logout (65.23), code rejection signals (65.16).
- **`AccountMiddleware` isn't in `develop`**: the previous plan listed it as already done. Now item 8.
- Redirect item (now 11) reversed: at 65.14.3, `ALLOWED_HOSTS = ["*"]` makes allauth accept **any** host in `next`
  (more permissive than 0.54), instead of falling back to `LOGIN_REDIRECT_URL`.
- pyjwt 2: no runtime usage, only already-compatible tests (previous plan: "3 files must be adapted").
- Migrations: added `account` 0008 / 0009 (unique primary email) and `socialaccount` 0005 (nullable `SocialToken.app`).
- Line numbers updated to `develop`. Added the test impact of the `OAuth2CallbackView` refactor.
- Added "Before the upgrade": tests for the current SSO behaviour, and the first-login logout bug found with a local
  mock IdP.
