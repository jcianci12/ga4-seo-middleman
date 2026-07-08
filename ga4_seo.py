#!/usr/bin/env python3
"""
GA4 SEO Middleman ? OAuth + Google Analytics Data API
======================================================
First run does OAuth dance (opens browser, you sign in, saves refresh token).
Subsequent runs use cached token to query GA4 without re-auth.

Usage:
  python ga4_seo.py auth                    # OAuth flow, saves token
  python ga4_seo.py report [days]           # Pull SEO report (default: last 30 days)
  python ga4_seo.py pages [days]            # Top organic landing pages
  python ga4_seo.py query [days]            # Queries from linked Search Console (GA4 derived)
  python ga4_seo.py gsc --site-url URL      # Real Search Console analytics (clicks/impressions/CTR)
  python ga4_seo.py sitemap-submit --site-url URL --sitemap-url URL  # Submit sitemap to GSC
  python ga4_seo.py realtime [--property ID] # Verify GA4 tracking is firing live

Scopes used:
  https://www.googleapis.com/auth/analytics.readonly
  https://www.googleapis.com/auth/webmasters.readonly (optional, for Search Console)

Before first run:
  - Download OAuth client_secrets.json from Google Cloud Console
  - Place it in this directory OR set CLIENT_SECRETS_PATH env var
"""

import argparse
import json
import sys
import webbrowser
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional

# -- Config ------------------------------------------------------------------
THIS_DIR = Path(__file__).resolve().parent
TOKEN_FILE = THIS_DIR / "ga4_token.json"
CLIENT_SECRETS = THIS_DIR / "client_secrets.json"
# Also check ~/.config/gws/ (shared with google-workspace crate)
GWS_SECRETS = Path.home() / ".config" / "gws" / "client_secret.json"

ANALYTICS_SCOPE = "https://www.googleapis.com/auth/analytics.readonly"
ADMIN_SCOPE = (
    "https://www.googleapis.com/auth/analytics.readonly"  # same scope, covers both APIs
)
SITEKIT_SCOPE = "https://www.googleapis.com/auth/webmasters.readonly"
SCOPES = [ANALYTICS_SCOPE, SITEKIT_SCOPE]


# -- Auth --------------------------------------------------------------------
def get_credentials():
    """Return valid credentials. Do OAuth dance if no cached token."""
    from google.oauth2.credentials import Credentials
    from google_auth_oauthlib.flow import InstalledAppFlow

    if TOKEN_FILE.exists():
        try:
            creds = Credentials.from_authorized_user_file(str(TOKEN_FILE), SCOPES)
            if creds and creds.valid:
                return creds
            if creds and creds.expired and creds.refresh_token:
                import google.auth.transport.requests

                creds.refresh(google.auth.transport.requests.Request())
                _save_token(creds)
                return creds
        except Exception as e:
            print(f"[!] Token refresh failed: {e}")
            print("[*] Deleting expired token and re-authenticating...")
            TOKEN_FILE.unlink(missing_ok=True)

    secrets_path = CLIENT_SECRETS if CLIENT_SECRETS.exists() else GWS_SECRETS
    if not secrets_path.exists():
        print(f"[!] client_secrets.json not found at: {CLIENT_SECRETS}")
        print(f"    or fallback: {GWS_SECRETS}")
        print(
            "    Download it from Google Cloud Console -> APIs & Services -> Credentials"
        )
        print("    Or set CLIENT_SECRETS_PATH environment variable.")
        sys.exit(1)

    print(f"[*] Using credentials: {secrets_path}")
    print("[*] Starting OAuth flow ? browser will open for Google sign-in...")
    flow = InstalledAppFlow.from_client_secrets_file(str(secrets_path), SCOPES)
    flow.run_local_server(
        host="localhost",
        port=8080,
        open_browser=True,
        success_message="[OK] Google sign-in complete. You may close this window.",
        # redirect_uri_trailing_slash=False,
    )
    creds = flow.credentials
    _save_token(creds)
    print(f"[OK] Token saved -> {TOKEN_FILE}")
    return creds


def _save_token(creds):
    data = {
        "token": creds.token,
        "refresh_token": creds.refresh_token,
        "token_uri": creds.token_uri,
        "client_id": creds.client_id,
        "client_secret": creds.client_secret,
        "scopes": creds.scopes,
        "expiry": creds.expiry.isoformat() if creds.expiry else None,
    }
    TOKEN_FILE.write_text(json.dumps(data, indent=2))


def print_token_info():
    """Show token summary for manual use in other tools."""
    from google.oauth2.credentials import Credentials

    if TOKEN_FILE.exists():
        creds = Credentials.from_authorized_user_file(str(TOKEN_FILE), SCOPES)
        print(f"Access token : {creds.token[:30]}...")
        print(f"Refresh token: {creds.refresh_token}")
        print(f"Expires      : {creds.expiry}")
    else:
        print("[!] No token cached. Run `python ga4_seo.py auth` first.")


# -- GA4 Queries -------------------------------------------------------------
PROPERTIES_FILE = THIS_DIR / "ga4_properties.json"


def load_properties():
    """Load cached property list: {property_id: label}."""
    if PROPERTIES_FILE.exists():
        return json.loads(PROPERTIES_FILE.read_text())
    return {}


def save_properties(props):
    PROPERTIES_FILE.write_text(json.dumps(props, indent=2))


def add_property(prop_id, label):
    props = load_properties()
    props[prop_id] = label
    save_properties(props)
    print(f"[OK] Added: {prop_id} = {label}")


def list_properties():
    props = load_properties()
    if not props:
        print(
            "[!] No properties saved. Use: python ga4_seo.py add <property_id> <label>"
        )
        return None
    print("Saved properties:")
    for pid, label in props.items():
        print(f"  {pid}  {label}")
    return props


def get_property_ids():
    """Return list of property IDs to query (all cached, or prompt for one)."""
    props = load_properties()
    if props:
        return list(props.keys())
    # fallback: prompt for single property
    pid = input(
        "Enter GA4 Property ID (numeric, find in Admin -> Property Settings): "
    ).strip()
    add_property(pid, pid)  # save with ID as label
    return [pid]


def discover_properties(creds):
    """Use Admin API to list all GA4 accounts + properties the user has access to."""
    from google.analytics.admin_v1beta import AnalyticsAdminServiceClient
    from google.analytics.admin_v1beta.types import ListAccountSummariesRequest

    admin = AnalyticsAdminServiceClient(credentials=creds)
    response = admin.list_account_summaries(request=ListAccountSummariesRequest())

    found = []
    print("\n  ACCOUNT                       | PROPERTY ID  | DISPLAY NAME")
    print(f"  {'-' * 30}-+-{'-' * 13}-+-{'-' * 30}")

    for account_summary in response.account_summaries:
        account_name = account_summary.display_name or account_summary.account
        for prop in account_summary.property_summaries:
            pid = prop.property.split("/")[-1]
            pname = prop.display_name or pid
            print(f"  {account_name:<30} | {pid:>12} | {pname:<30}")
            found.append((pid, pname))

    if not found:
        print("  (No GA4 properties found ? check account access)")
    else:
        print(
            f"\n  Total: {len(found)} properties across {len(response.account_summaries)} accounts"
        )
    return found


def build_client(creds):
    from google.analytics.data_v1beta import BetaAnalyticsDataClient

    return BetaAnalyticsDataClient(credentials=creds)


def run_seo_report(client, property_id, days=30):
    """Pull organic traffic report: sessions, users, bounce rate, conversions."""
    from google.analytics.data_v1beta.types import (
        DateRange,
        Dimension,
        Metric,
        RunReportRequest,
        FilterExpression,
        Filter,
    )

    end_date = datetime.now().date()
    start_date = end_date - timedelta(days=days)

    request = RunReportRequest(
        property=f"properties/{property_id}",
        date_ranges=[DateRange(start_date=str(start_date), end_date=str(end_date))],
        dimensions=[
            Dimension(name="date"),
            Dimension(name="sessionSourceMedium"),
        ],
        metrics=[
            Metric(name="sessions"),
            Metric(name="totalUsers"),
            Metric(name="bounceRate"),
            Metric(name="averageSessionDuration"),
            Metric(name="screenPageViews"),
        ],
        dimension_filter=FilterExpression(
            filter=Filter(
                field_name="sessionSourceMedium",
                string_filter=Filter.StringFilter(
                    match_type=Filter.StringFilter.MatchType.CONTAINS, value="organic"
                ),  # CONTAINS
            )
        ),
    )

    print(f"\n=------------------------------------------------------=")
    print(f"|  SEO ORGANIC TRAFFIC  ?  last {days} days  {start_date} -> {end_date} |")
    print(f"=------------------------------------------------------=")

    response = client.run_report(request)

    totals = {"sessions": 0, "users": 0, "pageviews": 0, "duration": 0.0, "bounce": 0.0}
    row_count = 0

    for row in response.rows:
        date_val = row.dimension_values[0].value
        source = row.dimension_values[1].value
        sessions = int(row.metric_values[0].value)
        users = int(row.metric_values[1].value)
        bounce = float(row.metric_values[2].value)
        duration = float(row.metric_values[3].value)
        pv = int(row.metric_values[4].value)

        totals["sessions"] += sessions
        totals["users"] += users
        totals["pageviews"] += pv
        totals["duration"] += duration
        totals["bounce"] += bounce
        row_count += 1

        if row_count <= 10:  # show first 10 rows
            print(f"\n  {date_val} | {source}")
            print(
                f"    Sessions: {sessions:>6}  Users: {users:>6}  Bounce: {bounce:.1f}%  Duration: {duration:.0f}s  PV: {pv}"
            )

    if row_count > 10:
        print(f"\n  ... ({row_count - 10} more rows)")

    print(f"\n  -- TOTALS --")
    print(f"  Sessions      : {totals['sessions']:,}")
    print(f"  Users         : {totals['users']:,}")
    print(f"  Pageviews     : {totals['pageviews']:,}")
    print(f"  Avg Bounce    : {totals['bounce'] / max(row_count, 1):.1f}%")
    print(f"  Avg Session   : {totals['duration'] / max(row_count, 1):.0f}s")
    print(f"  Rows returned : {row_count}")

    return response


def run_landing_pages(client, property_id, days=30):
    """Top organic landing pages by sessions."""
    from google.analytics.data_v1beta.types import (
        DateRange,
        Dimension,
        Metric,
        RunReportRequest,
        FilterExpression,
        Filter,
    )

    end_date = datetime.now().date()
    start_date = end_date - timedelta(days=days)

    request = RunReportRequest(
        property=f"properties/{property_id}",
        date_ranges=[DateRange(start_date=str(start_date), end_date=str(end_date))],
        dimensions=[
            Dimension(name="landingPage"),
        ],
        metrics=[
            Metric(name="sessions"),
            Metric(name="bounceRate"),
            Metric(name="averageSessionDuration"),
        ],
        dimension_filter=FilterExpression(
            filter=Filter(
                field_name="sessionSourceMedium",
                string_filter=Filter.StringFilter(
                    match_type=Filter.StringFilter.MatchType.CONTAINS, value="organic"
                ),
            )
        ),
        limit=20,
    )

    print(f"\n=------------------------------------------------------=")
    print(f"|  TOP ORGANIC LANDING PAGES  ?  last {days} days        |")
    print(f"=------------------------------------------------------=")

    response = client.run_report(request)

    if not response.rows:
        print("  (No organic data for this property)")
        return response

    print(f"\n  {'Page':<60} {'Sessions':>8}  {'Bounce':>7}  {'Duration':>8}")
    print(f"  {'-' * 60} {'-' * 8}  {'-' * 7}  {'-' * 8}")

    for row in response.rows:
        page = row.dimension_values[0].value[-58:]  # truncate for display
        # sanitize: strip emoji/non-printable chars for Windows terminal
        page = page.encode("ascii", errors="replace").decode("ascii")
        sessions = int(row.metric_values[0].value)
        bounce = float(row.metric_values[1].value)
        duration = float(row.metric_values[2].value)
        print(f"  {page:<60} {sessions:>8,}  {bounce:>6.1f}%  {duration:>7.0f}s")

    return response


def run_search_console(client, property_id, days=30):
    """Try fetching Search Console data if connected."""
    print("\n[!] Search Console queries not available via GA4 Data API alone.")
    print(
        "    Install Search Console link in GA4 -> Admin -> Property -> Search Console Links."
    )
    print("    Once linked, GA4 'query' dimension populates in standard reports.\n")
    print("    Pulling GA4 organic query data if available...")

    from google.analytics.data_v1beta.types import (
        DateRange,
        Dimension,
        Metric,
        RunReportRequest,
    )

    end_date = datetime.now().date()
    start_date = end_date - timedelta(days=days)

    # If Search Console IS linked, `googleOrganicQuery` dimension works
    request = RunReportRequest(
        property=f"properties/{property_id}",
        date_ranges=[DateRange(start_date=str(start_date), end_date=str(end_date))],
        dimensions=[
            Dimension(name="googleOrganicQuery"),
        ],
        metrics=[
            Metric(name="sessions"),
            Metric(name="averageSessionDuration"),
        ],
        limit=20,
    )

    response = client.run_report(request)

    if not response.rows:
        print("  (No data ? Search Console likely not linked to this property)\n")
        return

    print(f"\n  {'Query':<40} {'Sessions':>8}  {'Duration':>8}")
    print(f"  {'-' * 40} {'-' * 8}  {'-' * 8}")
    for row in response.rows:
        query = row.dimension_values[0].value[:38]
        sessions = int(row.metric_values[0].value)
        duration = float(row.metric_values[1].value)
        print(f"  {query:<40} {sessions:>8,}  {duration:>7.0f}s")


# -- Search Console API (real GSC, not GA4-derived) --------------------------
def build_webmasters_service(creds):
    """Build Search Console API service (requires google-api-python-client)."""
    try:
        import googleapiclient.discovery as discovery
    except ImportError:
        print("[!] google-api-python-client not installed.")
        print("    pip install google-api-python-client")
        return None
    return discovery.build("webmasters", "v3", credentials=creds)


def run_gsc_search_analytics(creds, site_url: str, days: int = 30):
    """Fetch real Search Console search analytics (clicks, impressions, CTR, position)."""
    service = build_webmasters_service(creds)
    if service is None:
        return

    end_date = datetime.now().date()
    start_date = end_date - timedelta(days=days)

    print(f"\n{'=' * 70}")
    print(f"  SEARCH CONSOLE ANALYTICS  |  {site_url}")
    print(f"  Last {days} days  ({start_date} -> {end_date})")
    print(f"{'=' * 70}")

    try:
        response = (
            service.searchanalytics()
            .query(
                siteUrl=site_url,
                body={
                    "startDate": str(start_date),
                    "endDate": str(end_date),
                    "dimensions": ["query"],
                    "rowLimit": 50,
                },
            )
            .execute()
        )
    except Exception as e:
        print(f"  [!] Search Console API error: {e}")
        print("  Verify the site is verified in Search Console.")
        return

    rows = response.get("rows", [])
    if not rows:
        print("  (No query data for this site)")
        return

    total_clicks = sum(r.get("clicks", 0) for r in rows)
    total_impressions = sum(r.get("impressions", 0) for r in rows)

    print(f"\n  {'Query':<40} {'Clicks':>7} {'Impr.':>8} {'CTR':>7} {'Pos':>6}")
    print(f"  {'-' * 40} {'-' * 7} {'-' * 8} {'-' * 7} {'-' * 6}")

    for row in rows:
        keys = row.get("keys", [])
        query = keys[0][:38] if keys else "(unknown)"
        clicks = row.get("clicks", 0)
        impressions = row.get("impressions", 0)
        ctr = row.get("ctr", 0) * 100
        position = row.get("position", 0)
        print(
            f"  {query:<40} {clicks:>7,} {impressions:>8,} {ctr:>6.1f}% {position:>5.1f}"
        )

    avg_position = sum(
        r.get("position", 0) * r.get("impressions", 1) for r in rows
    ) / max(total_impressions, 1)
    print(f"\n  -- TOTALS --")
    print(f"  Total Clicks      : {total_clicks:,}")
    print(f"  Total Impressions : {total_impressions:,}")
    print(
        f"  Avg CTR           : {(total_clicks / max(total_impressions, 1)) * 100:.1f}%"
    )
    print(f"  Avg Position      : {avg_position:.1f}")
    print(f"  Queries returned  : {len(rows)}")

    return response


def submit_sitemap(creds, site_url: str, sitemap_url: str):
    """Submit sitemap to Google Search Console.

    Requires webmasters (write) scope. If token only has webmasters.readonly,
    will prompt for re-auth.
    """
    # Check if we have write scope
    write_scope = "https://www.googleapis.com/auth/webmasters"
    if write_scope not in creds.scopes:
        print(f"\n[!] Token lacks write scope ({write_scope}).")
        print(f"    Current scopes: {creds.scopes}")
        print("    Re-authenticating with write scope...")
        creds = _reauth_with_write_scope()
        if creds is None:
            return

    service = build_webmasters_service(creds)
    if service is None:
        return

    print(f"\n[*] Submitting sitemap to Search Console...")
    print(f"    Site   : {site_url}")
    print(f"    Sitemap: {sitemap_url}")

    try:
        service.sitemaps().submit(
            siteUrl=site_url,
            feedpath=sitemap_url,
        ).execute()
        print(f"[OK] Sitemap submitted successfully!")
        print(f"    Check status: https://search.google.com/search-console/sitemaps")
    except Exception as e:
        print(f"[!] Submission failed: {e}")
        print("    Verify:")
        print(f"    1. {site_url} is a verified property in Search Console")
        print(f"    2. {sitemap_url} is accessible (HTTP 200)")
        print(f"    3. You have Owner or Full permission on the property")


def _reauth_with_write_scope():
    """Re-authenticate with webmasters write scope for sitemap submission."""
    from google_auth_oauthlib.flow import InstalledAppFlow

    write_scopes = [
        "https://www.googleapis.com/auth/analytics.readonly",
        "https://www.googleapis.com/auth/webmasters",
    ]

    secrets_path = CLIENT_SECRETS if CLIENT_SECRETS.exists() else GWS_SECRETS
    if not secrets_path.exists():
        print(f"[!] client_secrets.json not found at: {CLIENT_SECRETS}")
        sys.exit(1)

    print("[*] Starting OAuth flow with write scope (browser will open)...")
    flow = InstalledAppFlow.from_client_secrets_file(str(secrets_path), write_scopes)
    flow.run_local_server(
        host="localhost",
        port=8080,
        open_browser=True,
        success_message="[OK] Google sign-in complete. You may close this window.",
    )
    creds = flow.credentials
    _save_token(creds)
    print(f"[OK] Token saved with write scope -> {TOKEN_FILE}")
    return creds


# -- GA4 Real-time / DebugView ------------------------------------------------
def run_realtime_report(client, property_id):
    """Run GA4 real-time report to verify tracking is firing.

    Shows active users and recent events in last 30 minutes.
    Use this to confirm gtag.js is sending data correctly.
    """
    from google.analytics.data_v1beta.types import (
        Dimension,
        Metric,
        RunRealtimeReportRequest,
        MinuteRange,
    )

    print(f"\n{'=' * 60}")
    print(f"  GA4 REAL-TIME REPORT  |  property {property_id}")
    print(f"  (last 30 minutes of activity)")
    print(f"{'=' * 60}")

    # Request 1: Active users by page path
    request = RunRealtimeReportRequest(
        property=f"properties/{property_id}",
        dimensions=[
            Dimension(name="unifiedScreenName"),
        ],
        metrics=[
            Metric(name="activeUsers"),
            Metric(name="screenPageViews"),
        ],
        minute_ranges=[MinuteRange(start_minutes_ago=29, end_minutes_ago=0)],
        limit=20,
    )

    try:
        response = client.run_realtime_report(request)
    except Exception as e:
        print(f"  [!] Real-time report failed: {e}")
        return

    if not response.rows:
        print("\n  (No active users in last 30 minutes)")
        print("  Possible issues:")
        print("  - No visitors currently on site")
        print("  - gtag.js not firing (check browser DevTools -> Network -> collect?")
        print("  - Wrong property ID in gtag config")
        print("  - GA4 property created recently (data can take 24-48hrs to appear)")
        return

    print(f"\n  {'Page':<50} {'Users':>7} {'Views':>7}")
    print(f"  {'-' * 50} {'-' * 7} {'-' * 7}")

    total_users = 0
    for row in response.rows:
        page = row.dimension_values[0].value[-48:]
        users = int(row.metric_values[0].value)
        views = int(row.metric_values[1].value)
        total_users += users
        print(f"  {page:<50} {users:>7,} {views:>7,}")

    print(f"\n  [OK] Tracking confirmed — {total_users} active user(s)")
    print(f"  If you see data here, gtag.js is firing correctly.")
    print(f"  For deeper debugging, use GA4 DebugView in browser:")
    print(
        f"  https://analytics.google.com/analytics/web/#/a{property_id}/p{property_id}/debugview"
    )

    return response


# -- CLI ---------------------------------------------------------------------
def main():
    parser = argparse.ArgumentParser(description="GA4 SEO Middleman")
    sub = parser.add_subparsers(dest="command")

    sub.add_parser("auth", help="Run OAuth flow, save token")
    sub.add_parser("token", help="Show token info")
    sub.add_parser("list", help="List saved GA4 properties")
    sub.add_parser("discover", help="Auto-discover all GA4 properties via Admin API")

    savep = sub.add_parser(
        "save-discovered", help="Discover + save all found properties"
    )

    addp = sub.add_parser("add", help="Add a GA4 property")
    addp.add_argument("property_id", help="Numeric GA4 property ID")
    addp.add_argument("label", help="Short label (e.g. 'mysite.com')")

    rpt = sub.add_parser("report", help="Full organic traffic report (all properties)")
    rpt.add_argument("days", nargs="?", type=int, default=30)
    pgs = sub.add_parser("pages", help="Top organic landing pages (all properties)")
    pgs.add_argument("days", nargs="?", type=int, default=30)
    qry = sub.add_parser("query", help="Organic query data (Search Console)")
    qry.add_argument("days", nargs="?", type=int, default=30)

    # New Search Console API commands
    gscp = sub.add_parser(
        "gsc",
        help="Real Search Console search analytics (clicks, impressions, CTR, position)",
    )
    gscp.add_argument(
        "--site-url",
        required=True,
        help="Verified site URL in Search Console (e.g. https://yoursite.com)",
    )
    gscp.add_argument(
        "--days", type=int, default=30, help="Days to query (default: 30)"
    )
    gscp.add_argument(
        "--property", help="Optional: only run for specific GA4 property ID"
    )

    smp = sub.add_parser(
        "sitemap-submit",
        help="Submit sitemap to Google Search Console (requires write scope)",
    )
    smp.add_argument(
        "--site-url", required=True, help="Verified site URL in Search Console"
    )
    smp.add_argument(
        "--sitemap-url",
        required=True,
        help="Full sitemap URL (e.g. https://yoursite.com/sitemap.xml)",
    )

    rtp = sub.add_parser(
        "realtime", help="GA4 real-time report (verify tracking is firing)"
    )
    rtp.add_argument(
        "--property", help="Optional: specific GA4 property ID (default: all saved)"
    )

    args = parser.parse_args()

    if args.command == "auth":
        get_credentials()
        return

    if args.command == "token":
        print_token_info()
        return

    if args.command == "list":
        list_properties()
        return

    if args.command == "discover":
        creds = get_credentials()
        discover_properties(creds)
        return

    if args.command == "save-discovered":
        creds = get_credentials()
        found = discover_properties(creds)
        if found:
            for pid, label in found:
                add_property(pid, label)
            print(f"\n[OK] Saved {len(found)} properties.")
        return

    if args.command == "add":
        add_property(args.property_id, args.label)
        return

    if args.command is None:
        parser.print_help()
        return

    # All other commands need auth + properties
    creds = get_credentials()
    client = build_client(creds)

    # -- Standalone commands (don't need property loop) --
    if args.command == "gsc":
        run_gsc_search_analytics(creds, args.site_url, args.days)
        return

    if args.command == "sitemap-submit":
        submit_sitemap(creds, args.site_url, args.sitemap_url)
        return

    if args.command == "realtime":
        if args.property:
            run_realtime_report(client, args.property)
        else:
            property_ids = get_property_ids()
            if not property_ids:
                print("[!] No properties saved.")
                return
            for pid in property_ids:
                props = load_properties()
                label = props.get(pid, pid)
                print(f"\n  PROPERTY: {label}  ({pid})")
                run_realtime_report(client, pid)
        return

    # -- Property-loop commands --
    property_ids = get_property_ids()
    if not property_ids:
        print(
            "[!] No properties saved. Use: python ga4_seo.py add <property_id> <label>"
        )
        return

    for pid in property_ids:
        props = load_properties()
        label = props.get(pid, pid)
        print(f"\n{'=' * 60}")
        print(f"  PROPERTY: {label}  ({pid})")
        print(f"{'=' * 60}")

        if args.command == "report":
            run_seo_report(client, pid, args.days)
        elif args.command == "pages":
            run_landing_pages(client, pid, args.days)
        elif args.command == "query":
            run_search_console(client, pid, args.days)


if __name__ == "__main__":
    main()
