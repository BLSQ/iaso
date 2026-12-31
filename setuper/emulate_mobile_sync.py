#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.9"
# dependencies = ["requests"]
# ///
"""
Emulate the mobile app's entity and stock sync against a running Iaso server.

Reproduces the exact request pattern of GetOrgUnits.kt, FetchEntities.kt and FetchStockLedgerItems.kt
in iaso-mobile-app
(not a guess -- traced from the actual client code). The pyramid comes first, like in the app:
  - GET /api/mobile/orgunits/?app_id=...&limit=25000&page=N&shapes=true|false, starting at page 1,
    following `has_next` (`roots` only on page 1). `shapes` is true when the app has the
    SHOW_DETAIL_MAP_ON_MOBILE or MOBILE_ORG_UNIT_REGISTRY feature flag (read from /api/apps/<app_id>/),
    the server then caps the page at 1000 org units: a big pyramid takes many pages (145 on iaso-prod),
    the cursor (see below) saves their OFFSET and COUNT
Then the entities:
  - GET /api/mobile/entities/?app_id=...&page=N[&limit_date=...], starting at page 1
  - pagination is driven ONLY by `has_next` in the response body -- the client never
    uses `count`/`pages` to decide how many requests to make, they're display-only
  - a *full* sync (fresh install, nothing synced yet) omits `limit_date` entirely;
    pass --since to emulate an incremental sync instead
  - `limit` (page size) is never set by the client -- it always uses the server's
    default, so this script doesn't set it either
  - right after entities, the app also fetches GET /api/mobile/entities/deleted/
    with the same has_next-driven loop and no limit_date -- reproduced here too
  - the client treats ANY non-2xx response (404 included) as fatal: it aborts the
    whole sync stage, no automatic retry. This script surfaces that loudly instead
    of silently working around it, so a 404 here means a real device would break.
Then the stock ledger items, when the app has the MOBILE_STOCK feature flag:
  - GET /api/mobile/stockledgeritems/?app_id=...&page=N&limit=1000[&last_sync=...], starting at
    page 1, following `has_next`, no cursor
  - `last_sync` is the STOCK_LEDGER_ITEM last sync date (yyyy-MM-ddTHH:mm:ssZ, GMT), but the app
    never saves it (no saveSync(STOCK_LEDGER_ITEM)), so it's always omitted: every sync is a full
    one. Pass --stock-since to emulate what an incremental sync would cost

By default the next pages pass the `next_cursor` of the previous page as `cursor`
(keyset pagination): only page 1 is counted, `count`/`pages` come back null afterwards and
the count of page 1 is kept for display. `page` is still sent: a server without cursor
support returns no `next_cursor`, so the script keeps paging (and counting) by page number.
--no-cursor pages by page number only, counting every page (the old app behaviour).

The summary gives, per stage, the median, p90 and max time (with the slowest page) of the pages 1, 2-10, 11-40, 41-80 and 81+: paging by
page number is an OFFSET, a deep page costs more than the first ones (iaso-prod, 145 pages of 1000 org units with
shapes: ~0.75s for page 1, ~3s past page 40). The server caches each org unit page for 5 minutes (per app, page,
shapes, cursor and user roots): run it twice within 5 minutes and the second run measures the cache, not the queries.

Then, with --search N, the online duplicate search (FindEntitiesOnline.kt) for N of the synced entities:
  - GET /api/mobile/entitytypes/<entity_type_id>/entities/?app_id=...&json_content=<jsonlogic>, no limit/page:
    the app reads `results` (EntitiesResponse.entities) of that single response, nothing else
  - the jsonlogic is built like FiltersToJsonLogic.kt: one `==` on a field, `and` of several. The fields are the
    entity type's `fields_duplicate_search` (from GET /api/mobile/entitytypes/), else its `fields_list_view`, and
    the values come from the synced entity's defining instance
  - each search must return the entity it was built from; `count` must not be null (see MobileEntitiesSetPagination)

Usage:
    uv run setuper/emulate_mobile_sync.py --app-id myaccount
    uv run setuper/emulate_mobile_sync.py --app-id myaccount --username bob --password secret
    uv run setuper/emulate_mobile_sync.py --app-id myaccount --since 2026-08-24
    uv run setuper/emulate_mobile_sync.py --app-id myaccount --skip-deleted
    uv run setuper/emulate_mobile_sync.py --app-id myaccount --no-cursor
    uv run setuper/emulate_mobile_sync.py --app-id myaccount --skip-entities   # pyramid and stock only
    uv run setuper/emulate_mobile_sync.py --app-id myaccount --skip-pyramid --skip-entities   # stock only
    uv run setuper/emulate_mobile_sync.py --app-id myaccount --stock-since 2026-10-01T00:00:00Z
    uv run setuper/emulate_mobile_sync.py --app-id myaccount --skip-pyramid --max-pages 1 --search 20
    uv run setuper/emulate_mobile_sync.py --app-id myaccount --skip-pyramid --max-pages 1 --search 20 --search-fields name

Credentials/server default to setuper/credentials.py (the same file setuper.py uses)
when present; override with --server/--username/--password.
"""

import argparse
import json
import statistics
import sys
import time

from pathlib import Path

import requests


def load_credentials():
    """Reuse setuper/credentials.py if present (same file setuper.py itself uses)."""
    sys.path.insert(0, str(Path(__file__).parent))
    try:
        import credentials  # type: ignore

        return credentials.SERVER, credentials.ADMIN_USER_NAME, credentials.ADMIN_PASSWORD
    except ImportError:
        return "http://localhost:8081", None, None


def authenticate(server, username, password):
    r = requests.post(f"{server}/api/token/", json={"username": username, "password": password})
    r.raise_for_status()
    token = r.json()["access"]
    return {"Authorization": f"Bearer {token}"}


# GetOrgUnits.kt DEFAULT_LIMIT: the app always asks for 25k org units per page.
ORG_UNITS_LIMIT = 25_000
# FetchStockLedgerItems.kt DEFAULT_LIMIT
STOCK_LEDGER_ITEMS_LIMIT = 1000
# page ranges of the timing summary: the server pages by OFFSET, so a deep page costs more than page 1
# (iaso-prod, 145 pages of 1000 org units with shapes: ~0.75s for page 1, ~3s past page 40)
DEPTH_BUCKETS = [(1, 1), (2, 10), (11, 40), (41, 80), (81, None)]


def get_feature_flags(server, headers, app_id):
    """The app's feature flag codes, as the app reads them (RefreshFeatureFlags.kt)."""
    # /api/apps/current/?app_id=: /api/apps/<app_id>/ only matches [\w.]+, a hyphenated app_id (demo-dev) 404s
    r = requests.get(f"{server}/api/apps/current/", params={"app_id": app_id}, headers=headers)
    r.raise_for_status()
    return {flag["code"] for flag in r.json().get("feature_flags", [])}


def sync_paginated(
    server, headers, path, params, label, max_pages=None, use_cursor=False, results_key="results", rows=None
):
    """Follow `has_next` exactly like FetchEntities.kt's do-while loop: never uses
    count/pages to decide how many pages to request, only has_next.

    With use_cursor, the logic the app would follow: always send `page`, add `cursor` only
    when the previous page returned a `next_cursor`. A server without cursor support returns
    none, so the next page is fetched (and counted) by page number, the old way.

    `rows`, when given, collects the results of every page."""
    page = 1
    total = 0
    server_count = None
    cursor = None
    cursor_pages = 0
    page_times = {}  # page number -> seconds
    t0 = time.perf_counter()
    while True:
        page_params = {**params, "page": page}
        if cursor:
            page_params["cursor"] = cursor
            cursor_pages += 1
        page_t0 = time.perf_counter()
        r = requests.get(f"{server}{path}", params=page_params, headers=headers)
        page_elapsed = time.perf_counter() - page_t0
        page_times[page] = page_elapsed

        if r.status_code == 404:
            # The real client has no code path that treats this as "pagination done" --
            # it throws and aborts the whole sync stage. Surface it loudly here too.
            print(f"  [{label}] page {page}: 404 Not Found -- this would ABORT the sync on a real device")

        r.raise_for_status()
        data = r.json()
        results = data.get(results_key, [])
        if data.get("roots") is not None:
            print(f"  [{label}] roots: {data['roots']}")
        total += len(results)
        if rows is not None:
            rows.extend(results)
        if data.get("count") is not None:
            server_count = data["count"]
        has_next = data.get("has_next", False)
        if use_cursor:
            cursor = data.get("next_cursor")

        print(
            f"  [{label}] page {page}: {len(results)} rows in {page_elapsed:.2f}s "
            f"(running total {total}/{server_count}, has_next={has_next}"
            f"{f', next_cursor={cursor}' if use_cursor else ''})"
        )
        if use_cursor and has_next and cursor is None and page == 1:
            print(f"  [{label}] no next_cursor (server without cursor support): paging by page number, the old way")

        if not has_next:
            break
        if max_pages is not None and page >= max_pages:
            print(f"  [{label}] stopping at --max-pages={max_pages} (has_next was still true -- not a real end)")
            break
        page += 1

    elapsed = time.perf_counter() - t0
    print(f"[{label}] done: {total} rows over {page} page(s) ({cursor_pages} by cursor) in {elapsed:.2f}s\n")
    return total, page, elapsed, page_times


def depth_summary(page_times):
    """Median, p90 and max seconds (with the slowest page) per range of page numbers (DEPTH_BUCKETS)."""
    lines = []
    for first, last in DEPTH_BUCKETS:
        bucket = {page: t for page, t in page_times.items() if page >= first and (last is None or page <= last)}
        if not bucket:
            continue
        times = list(bucket.values())
        slowest = max(bucket, key=bucket.get)
        pages = str(first) if first == last else f"{first}-{last}" if last else f"{first}+"
        # p90 needs 2 values; with one page, it is that page's time
        p90 = statistics.quantiles(times, n=10, method="inclusive")[-1] if len(times) > 1 else times[0]
        lines.append(
            f"  pages {pages:7} {len(times):4} page(s)  median {statistics.median(times):.2f}s  p90 {p90:.2f}s  "
            f"max {bucket[slowest]:.2f}s (page {slowest})"
        )
    return lines


def defining_values(entity, fields):
    """The entity's answers to `fields`, from its defining instance (as the app has them after the sync)."""
    for instance in entity["instances"]:
        if instance["id"] == entity["defining_instance_id"]:
            return {field: instance["json"][field] for field in fields if instance["json"].get(field) not in (None, "")}
    return {}


def to_json_logic(values):
    """FiltersToJsonLogic.kt: one EQUALS filter as is, several in an `and`."""
    filters = [{"==": [{"var": field}, value]} for field, value in values.items()]
    # JSONObject.toString() keeps non-ASCII characters as they are, it doesn't \u-escape them.
    return json.dumps(filters[0] if len(filters) == 1 else {"and": filters}, ensure_ascii=False)


def search_entities_online(server, headers, app_id, entities, searches, search_fields=None, with_count=None):
    """FindEntitiesOnline.kt for `searches` synced entities spread over the list: returns (searches, misses, seconds).

    `search_fields`: the fields the user filled in, instead of all the type's duplicate search fields.
    `with_count`: sent as is when given, like a future app (today's app doesn't send it)."""
    r = requests.get(f"{server}/api/mobile/entitytypes/", params={"app_id": app_id}, headers=headers)
    r.raise_for_status()
    # The sync serializes entity_type_id as a string, entitytypes ids are numbers.
    entity_types = {str(entity_type["id"]): entity_type for entity_type in r.json()["results"]}

    candidates = []
    for entity in entities:
        entity_type = entity_types.get(str(entity["entity_type_id"]))
        if entity_type is None:
            continue
        fields = search_fields or entity_type["fields_duplicate_search"] or entity_type["fields_list_view"]
        values = defining_values(entity, fields)
        if values:
            candidates.append((entity, values))
    if not candidates:
        print("[search] no synced entity has a value for its type's duplicate search / list view fields\n")
        return 0, 0, 0.0
    step = max(1, len(candidates) // searches)
    sample = candidates[::step][:searches]

    misses = 0
    t0 = time.perf_counter()
    for entity, values in sample:
        search_t0 = time.perf_counter()
        r = requests.get(
            f"{server}/api/mobile/entitytypes/{entity['entity_type_id']}/entities/",
            params={
                "app_id": app_id,
                "json_content": to_json_logic(values),
                **({"with_count": with_count} if with_count else {}),
            },
            headers=headers,
        )
        search_elapsed = time.perf_counter() - search_t0
        r.raise_for_status()
        data = r.json()
        found_ids = {found["id"] for found in data["results"]}
        found = entity["id"] in found_ids
        misses += not found
        problems = []
        if not found:
            problems.append("entity NOT in results")
        if data.get("count") is None and with_count != "false":
            problems.append("count is null")
        print(
            f"  [search] {values}: {len(data['results'])} results (count={data.get('count')}) "
            f"in {search_elapsed:.2f}s{' -- ' + ', '.join(problems) if problems else ''}"
        )
    elapsed = time.perf_counter() - t0
    print(f"[search] done: {len(sample)} searches, {misses} without their entity, in {elapsed:.2f}s\n")
    return len(sample), misses, elapsed


def main():
    # Line-buffer stdout so progress shows up immediately when piped/redirected, not just at exit.
    sys.stdout.reconfigure(line_buffering=True)

    default_server, default_user, default_password = load_credentials()

    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--server", default=default_server, help=f"Iaso server URL (default: {default_server})")
    parser.add_argument(
        "--max-pages",
        type=int,
        default=None,
        help="Testing convenience only -- stop after N pages instead of following has_next to the end "
        "(the real app has no such cap and always syncs everything)",
    )
    parser.add_argument(
        "--app-id", required=True, help="Project app_id to sync (e.g. the account name created by setuper.py)"
    )
    parser.add_argument("--username", default=default_user, help="User to sync as (defaults to setuper/credentials.py)")
    parser.add_argument(
        "--password", default=default_password, help="Password for --username (defaults to setuper/credentials.py)"
    )
    parser.add_argument(
        "--since", default=None, help="limit_date (YYYY-MM-DD) for an incremental sync; omit for a full sync"
    )
    parser.add_argument("--skip-deleted", action="store_true", help="Skip the paired /entities/deleted/ fetch")
    parser.add_argument("--skip-pyramid", action="store_true", help="Skip the /orgunits/ (pyramid) fetch")
    parser.add_argument("--skip-entities", action="store_true", help="Skip the /entities/ (and deleted) fetch")
    parser.add_argument(
        "--shapes",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="Request org unit shapes; defaults to what the app does, from the project's feature flags",
    )
    parser.add_argument(
        "--stock",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="Fetch the stock ledger items; defaults to what the app does, from the MOBILE_STOCK feature flag",
    )
    parser.add_argument(
        "--stock-since",
        default=None,
        help="last_sync (yyyy-MM-ddTHH:mm:ssZ) for the stock ledger items; omitted by default, like the app",
    )
    parser.add_argument(
        "--cursor",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Follow next_cursor (keyset pagination) after page 1, only page 1 is counted; "
        "--no-cursor pages by page number, counting every page",
    )
    parser.add_argument(
        "--search",
        type=int,
        default=0,
        metavar="N",
        help="After the entity sync, run the online duplicate search for N synced entities (needs the entity sync)",
    )
    parser.add_argument(
        "--search-with-count",
        choices=["true", "false"],
        default=None,
        help="Send with_count with --search, like a future app (default: not sent, like today's app)",
    )
    parser.add_argument(
        "--search-fields",
        type=lambda value: value.split(","),
        default=None,
        help="Comma-separated fields the user fills in for --search (default: the type's duplicate search fields, "
        "else its list view fields)",
    )
    args = parser.parse_args()

    if args.search and args.skip_entities:
        parser.error("--search needs the entity sync: drop --skip-entities")

    if not args.username or not args.password:
        parser.error("--username/--password required (or set ADMIN_USER_NAME/ADMIN_PASSWORD in setuper/credentials.py)")

    print(f"Authenticating as {args.username} on {args.server}")
    headers = authenticate(args.server, args.username, args.password)

    timings = {}  # stage -> (rows, pages, seconds, {page: seconds})
    feature_flags = None
    if args.shapes is None or args.stock is None:
        feature_flags = get_feature_flags(args.server, headers, args.app_id)

    count_kind = "cursor when the server supports it" if args.cursor else "page numbers, count on every page"
    if not args.skip_pyramid:
        shapes = args.shapes
        if shapes is None:
            shapes = bool(feature_flags & {"SHOW_DETAIL_MAP_ON_MOBILE", "MOBILE_ORG_UNIT_REGISTRY"})
        print(
            f"\n=== Pyramid sync emulation: app_id={args.app_id} (limit={ORG_UNITS_LIMIT}, shapes={shapes}, {count_kind}) ==="
        )
        timings["org units"] = sync_paginated(
            args.server,
            headers,
            "/api/mobile/orgunits/",
            # Retrofit sends the Boolean as "true"/"false", the server only checks for "true".
            {"app_id": args.app_id, "limit": ORG_UNITS_LIMIT, "shapes": str(shapes).lower()},
            "org units",
            max_pages=args.max_pages,
            use_cursor=args.cursor,
            results_key="orgUnits",
        )

    if not args.skip_entities:
        sync_kind = f"limit_date={args.since}" if args.since else "limit_date omitted -- first/full sync"
        print(f"\n=== Entity sync emulation: app_id={args.app_id} ({sync_kind}, {count_kind}) ===")

        synced_entities = [] if args.search else None
        entity_params = {"app_id": args.app_id}
        if args.since:
            entity_params["limit_date"] = args.since

        timings["entities"] = sync_paginated(
            args.server,
            headers,
            "/api/mobile/entities/",
            entity_params,
            "entities",
            max_pages=args.max_pages,
            use_cursor=args.cursor,
            rows=synced_entities,
        )

        if not args.skip_deleted:
            timings["deleted"] = sync_paginated(
                args.server,
                headers,
                "/api/mobile/entities/deleted/",
                {"app_id": args.app_id},
                "deleted",
                max_pages=args.max_pages,
                use_cursor=args.cursor,
            )

    search = None
    if args.search:
        print(f"\n=== Online search emulation: app_id={args.app_id} ({args.search} synced entities) ===")
        search = search_entities_online(
            args.server,
            headers,
            args.app_id,
            synced_entities,
            args.search,
            args.search_fields,
            args.search_with_count,
        )

    stock = args.stock if args.stock is not None else "MOBILE_STOCK" in feature_flags
    if stock:
        sync_kind = f"last_sync={args.stock_since}" if args.stock_since else "last_sync omitted, like the app"
        print(
            f"\n=== Stock ledger items sync emulation: app_id={args.app_id} "
            f"(limit={STOCK_LEDGER_ITEMS_LIMIT}, {sync_kind}) ==="
        )
        stock_params = {"app_id": args.app_id, "limit": STOCK_LEDGER_ITEMS_LIMIT}
        if args.stock_since:
            stock_params["last_sync"] = args.stock_since
        timings["stock"] = sync_paginated(
            args.server,
            headers,
            "/api/mobile/stockledgeritems/",
            stock_params,
            "stock ledger items",
            max_pages=args.max_pages,
        )

    print("=== Summary ===")
    for stage, (rows, pages, seconds, page_times) in timings.items():
        print(f"{stage + ':':10} {rows} rows / {pages} page(s) / {seconds:.2f}s")
        if pages > 1:
            print("\n".join(depth_summary(page_times)))
    total_seconds = sum(timing[2] for timing in timings.values())
    if search:
        searches, misses, search_seconds = search
        print(f"{'search:':10} {searches} searches / {misses} without their entity / {search_seconds:.2f}s")
        total_seconds += search_seconds
    print(f"total wall time: {total_seconds:.2f}s")


if __name__ == "__main__":
    main()
