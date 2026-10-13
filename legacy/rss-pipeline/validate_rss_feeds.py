#!/usr/bin/env python3
"""
Validate RSS feeds and mark them as active/inactive/error in Baserow.

A feed is considered "active" if it has published content within the last 6 months.

Usage:
    python validate_rss_feeds.py              # Dry run
    python validate_rss_feeds.py --apply      # Update Baserow
    python validate_rss_feeds.py --country Sweden --apply
    python validate_rss_feeds.py --limit 50   # Test with first 50
"""

import requests
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta
from dateutil import parser as date_parser
from concurrent.futures import ThreadPoolExecutor, as_completed
import argparse
import sys
import re

BASEROW_URL = "http://77.42.40.207"
BASEROW_TOKEN = "REDACTED"
TABLE_ID = 745

# How many days old before a feed is considered inactive
INACTIVE_THRESHOLD_DAYS = 180  # ~6 months

# Request settings
TIMEOUT = 15
MAX_WORKERS = 10
USER_AGENT = "MusemaniacBot/1.0 (RSS Validator; contact@musemaniac.com)"

# Field IDs - UPDATE THESE after creating fields in Baserow
FIELD_IDS = {
    "rss": "field_7194",
    "country": "field_7192",
    "name": "field_7191",
    # These need to be updated after you create the fields:
    "rss_status": None,  # Will be set after field creation
    "rss_last_checked": None,
    "rss_last_post_date": None,
}


def get_field_ids():
    """Fetch current field IDs from Baserow."""
    response = requests.get(
        f"{BASEROW_URL}/api/database/fields/table/{TABLE_ID}/",
        headers={"Authorization": f"Token {BASEROW_TOKEN}"}
    )
    response.raise_for_status()
    fields = response.json()

    field_map = {}
    for field in fields:
        field_map[field["name"]] = f"field_{field['id']}"

    return field_map


def get_museums_with_rss(country=None, limit=None, recheck=False):
    """Get museums that have RSS feeds."""
    print("Fetching museums with RSS feeds...")

    museums = []
    page = 1

    while True:
        params = {
            "filter__field_7194__not_empty": "true",
            "size": 200,
            "page": page
        }

        if country:
            params["filter__field_7192__equal"] = country

        response = requests.get(
            f"{BASEROW_URL}/api/database/rows/table/{TABLE_ID}/",
            params=params,
            headers={"Authorization": f"Token {BASEROW_TOKEN}"}
        )
        response.raise_for_status()
        data = response.json()

        museums.extend(data["results"])

        if not data["next"]:
            break
        page += 1

        if limit and len(museums) >= limit:
            museums = museums[:limit]
            break

    print(f"Found {len(museums)} museums with RSS feeds")
    return museums


def parse_date(date_str):
    """Parse various date formats from RSS feeds."""
    if not date_str:
        return None

    try:
        # dateutil parser handles most formats
        return date_parser.parse(date_str, fuzzy=True)
    except:
        return None


def get_latest_post_date(feed_content):
    """Extract the most recent post date from RSS/Atom feed content."""
    try:
        # Clean up content
        feed_content = feed_content.strip()

        # Handle BOM
        if feed_content.startswith('\ufeff'):
            feed_content = feed_content[1:]

        # Parse XML
        root = ET.fromstring(feed_content)

        dates = []

        # RSS 2.0 format
        for item in root.findall('.//item'):
            pub_date = item.find('pubDate')
            if pub_date is not None and pub_date.text:
                parsed = parse_date(pub_date.text)
                if parsed:
                    dates.append(parsed)

        # RSS 1.0 / RDF format
        namespaces = {'dc': 'http://purl.org/dc/elements/1.1/'}
        for item in root.findall('.//{http://purl.org/rss/1.0/}item'):
            dc_date = item.find('dc:date', namespaces)
            if dc_date is not None and dc_date.text:
                parsed = parse_date(dc_date.text)
                if parsed:
                    dates.append(parsed)

        # Atom format
        for entry in root.findall('.//{http://www.w3.org/2005/Atom}entry'):
            published = entry.find('{http://www.w3.org/2005/Atom}published')
            updated = entry.find('{http://www.w3.org/2005/Atom}updated')

            for date_elem in [published, updated]:
                if date_elem is not None and date_elem.text:
                    parsed = parse_date(date_elem.text)
                    if parsed:
                        dates.append(parsed)

        # Also check channel/feed level dates
        for date_tag in ['lastBuildDate', 'pubDate', 'updated', 'modified']:
            for elem in root.iter():
                if elem.tag.endswith(date_tag) or elem.tag == date_tag:
                    if elem.text:
                        parsed = parse_date(elem.text)
                        if parsed:
                            dates.append(parsed)

        if dates:
            return max(dates)

        return None

    except ET.ParseError:
        return None
    except Exception as e:
        return None


def validate_feed(museum, session):
    """Validate a single RSS feed and return its status."""
    rss_url = museum["field_7194"]
    museum_name = museum["field_7191"]
    row_id = museum["id"]

    result = {
        "row_id": row_id,
        "name": museum_name,
        "rss_url": rss_url,
        "status": "error",
        "last_post_date": None,
        "error_message": None
    }

    try:
        # Clean URL (handle HTML entities)
        rss_url = rss_url.replace("&amp;", "&")

        response = session.get(
            rss_url,
            timeout=TIMEOUT,
            headers={"User-Agent": USER_AGENT},
            allow_redirects=True
        )

        if response.status_code != 200:
            result["error_message"] = f"HTTP {response.status_code}"
            return result

        # Get latest post date
        last_post_date = get_latest_post_date(response.text)

        if last_post_date is None:
            result["error_message"] = "Could not parse feed dates"
            return result

        result["last_post_date"] = last_post_date

        # Determine if active
        cutoff = datetime.now() - timedelta(days=INACTIVE_THRESHOLD_DAYS)

        # Handle timezone-aware vs naive datetimes
        if last_post_date.tzinfo is not None:
            from datetime import timezone
            cutoff = cutoff.replace(tzinfo=timezone.utc)

        if last_post_date > cutoff:
            result["status"] = "active"
        else:
            result["status"] = "inactive"

        return result

    except requests.exceptions.Timeout:
        result["error_message"] = "Connection timeout"
        return result
    except requests.exceptions.SSLError:
        result["error_message"] = "SSL certificate error"
        return result
    except requests.exceptions.ConnectionError:
        result["error_message"] = "Connection failed"
        return result
    except Exception as e:
        result["error_message"] = str(e)[:100]
        return result


def validate_all_feeds(museums, max_workers=MAX_WORKERS):
    """Validate all RSS feeds in parallel."""
    print(f"\nValidating {len(museums)} feeds...")
    print(f"Using {max_workers} parallel workers\n")

    results = {
        "active": [],
        "inactive": [],
        "error": []
    }

    session = requests.Session()
    checked = 0

    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        futures = {
            executor.submit(validate_feed, museum, session): museum
            for museum in museums
        }

        for future in as_completed(futures):
            checked += 1

            try:
                result = future.result()
                results[result["status"]].append(result)

                # Format output
                if result["status"] == "active":
                    date_str = result["last_post_date"].strftime("%Y-%m-%d") if result["last_post_date"] else "?"
                    print(f"  [{checked}/{len(museums)}] {result['name']}: ACTIVE (last post: {date_str})")
                elif result["status"] == "inactive":
                    date_str = result["last_post_date"].strftime("%Y-%m-%d") if result["last_post_date"] else "?"
                    print(f"  [{checked}/{len(museums)}] {result['name']}: INACTIVE (last post: {date_str})")
                else:
                    print(f"  [{checked}/{len(museums)}] {result['name']}: ERROR ({result['error_message']})")

            except Exception as e:
                print(f"  [{checked}/{len(museums)}] Error processing: {e}")

    return results


def update_baserow(results, field_map, dry_run=True):
    """Update Baserow with validation results."""
    all_results = results["active"] + results["inactive"] + results["error"]

    if not all_results:
        print("\nNo results to update.")
        return

    # Check if we have the required fields
    rss_status_field = field_map.get("rss_status")
    rss_last_checked_field = field_map.get("rss_last_checked")
    rss_last_post_date_field = field_map.get("rss_last_post_date")

    if not rss_status_field:
        print("\n" + "=" * 60)
        print("ERROR: rss_status field not found in Baserow!")
        print("=" * 60)
        print("\nPlease add the following fields to your Museums table:\n")
        print("  1. rss_status (Single select)")
        print("     Options: unchecked (gray), active (green), inactive (red), error (orange)")
        print("  2. rss_last_checked (Date with time)")
        print("  3. rss_last_post_date (Date)")
        print("\nThen run this script again.")
        return

    if dry_run:
        print(f"\n=== DRY RUN - Would update {len(all_results)} museums ===\n")
        print("(Run with --apply to actually update Baserow)")
        return

    print(f"\n=== Updating {len(all_results)} museums in Baserow ===\n")

    success = 0
    failed = 0
    now = datetime.now().isoformat()

    for i, result in enumerate(all_results):
        update_data = {}

        # Set status
        update_data[rss_status_field] = result["status"]

        # Set last checked date
        if rss_last_checked_field:
            update_data[rss_last_checked_field] = now

        # Set last post date
        if rss_last_post_date_field and result["last_post_date"]:
            update_data[rss_last_post_date_field] = result["last_post_date"].strftime("%Y-%m-%d")

        try:
            response = requests.patch(
                f"{BASEROW_URL}/api/database/rows/table/{TABLE_ID}/{result['row_id']}/",
                json=update_data,
                headers={
                    "Authorization": f"Token {BASEROW_TOKEN}",
                    "Content-Type": "application/json"
                }
            )
            response.raise_for_status()
            success += 1

            if (i + 1) % 50 == 0:
                print(f"  Updated {i + 1}/{len(all_results)} museums...")

        except Exception as ex:
            failed += 1
            print(f"  FAILED: {result['name']} - {ex}")

    print(f"\nComplete: {success} updated, {failed} failed")


def main():
    parser = argparse.ArgumentParser(description="Validate RSS feeds and update Baserow")
    parser.add_argument("--apply", action="store_true", help="Actually update Baserow (default is dry-run)")
    parser.add_argument("--country", help="Only check feeds for a specific country")
    parser.add_argument("--limit", type=int, help="Only check first N feeds")
    parser.add_argument("--recheck", action="store_true", help="Re-check already validated feeds")
    args = parser.parse_args()

    print("=" * 60)
    if args.apply:
        print("RSS FEED VALIDATION")
    else:
        print("RSS FEED VALIDATION - DRY RUN")
    print("=" * 60 + "\n")

    # Get current field map
    print("Fetching Baserow field configuration...")
    try:
        field_map = get_field_ids()
        print(f"Found {len(field_map)} fields")

        # Check for required fields
        if "rss_status" not in field_map:
            print("\n⚠️  WARNING: 'rss_status' field not found!")
            print("   Please add it in Baserow before running with --apply")
    except Exception as e:
        print(f"Error fetching fields: {e}")
        field_map = {}

    # Get museums
    museums = get_museums_with_rss(
        country=args.country,
        limit=args.limit,
        recheck=args.recheck
    )

    if not museums:
        print("No museums with RSS feeds found.")
        return

    # Validate feeds
    results = validate_all_feeds(museums)

    # Summary
    print("\n" + "=" * 60)
    print("SUMMARY")
    print("=" * 60)
    total = len(results["active"]) + len(results["inactive"]) + len(results["error"])
    print(f"  Active:   {len(results['active']):4} ({100*len(results['active'])/total:.1f}%)")
    print(f"  Inactive: {len(results['inactive']):4} ({100*len(results['inactive'])/total:.1f}%)")
    print(f"  Error:    {len(results['error']):4} ({100*len(results['error'])/total:.1f}%)")
    print("=" * 60)

    # Update Baserow
    update_baserow(results, field_map, dry_run=not args.apply)


if __name__ == "__main__":
    main()
