#!/usr/bin/env python3
"""
Ingest content from active RSS feeds into Content Entries table.

Usage:
    python ingest_rss_content.py              # Dry run
    python ingest_rss_content.py --apply      # Actually insert content
    python ingest_rss_content.py --limit 10   # Test with 10 museums
"""

import requests
import xml.etree.ElementTree as ET
from datetime import datetime
from dateutil import parser as date_parser
from concurrent.futures import ThreadPoolExecutor, as_completed
import argparse
import re
import html
import time

# Configuration
BASEROW_URL = "http://77.42.40.207"
BASEROW_TOKEN = "REDACTED"
MUSEUMS_TABLE_ID = 745
CONTENT_TABLE_ID = 746

# Field IDs for Content Entries table
CONTENT_FIELDS = {
    "title": "field_7210",
    "museum_link": "field_7211",
    "source_type": "field_7213",
    "source_url": "field_7214",
    "original_text": "field_7215",
    "english_summary": "field_7216",
    "image_url": "field_7217",
    "published_date": "field_7218",
    "ingested_date": "field_7219",
    "status": "field_7220",
    "categories": "field_7221",
}

# Request settings
TIMEOUT = 15
MAX_WORKERS = 5
USER_AGENT = "MusemaniacBot/1.0 (RSS Ingestion)"


def get_active_museums(limit=None):
    """Get museums with active RSS feeds."""
    print("Fetching museums with active RSS feeds...")

    museums = []
    page = 1

    while True:
        response = requests.get(
            f"{BASEROW_URL}/api/database/rows/table/{MUSEUMS_TABLE_ID}/",
            params={
                "filter__field_7194__not_empty": "true",  # has RSS
                "filter__field_7204__single_select_equal": "3055",  # rss_status = active (ID 3055)
                "size": 200,
                "page": page
            },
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

    print(f"Found {len(museums)} museums with active RSS feeds")
    return museums


def get_existing_urls():
    """Get all source_urls already in Content Entries to avoid duplicates."""
    print("Fetching existing content URLs...")

    urls = set()
    page = 1

    while True:
        response = requests.get(
            f"{BASEROW_URL}/api/database/rows/table/{CONTENT_TABLE_ID}/",
            params={"size": 200, "page": page},
            headers={"Authorization": f"Token {BASEROW_TOKEN}"}
        )
        response.raise_for_status()
        data = response.json()

        for row in data["results"]:
            url = row.get(CONTENT_FIELDS["source_url"])
            if url:
                urls.add(url)

        if not data["next"]:
            break
        page += 1

    print(f"Found {len(urls)} existing content entries")
    return urls


def clean_html(text):
    """Remove HTML tags and decode entities."""
    if not text:
        return ""
    # Remove HTML tags
    text = re.sub(r'<[^>]+>', '', text)
    # Decode HTML entities
    text = html.unescape(text)
    # Clean up whitespace
    text = re.sub(r'\s+', ' ', text).strip()
    return text


def parse_date(date_str):
    """Parse various date formats."""
    if not date_str:
        return None
    try:
        return date_parser.parse(date_str, fuzzy=True)
    except:
        return None


def extract_image_url(item, namespaces):
    """Try to extract an image URL from RSS item."""
    # Try media:content
    media_content = item.find('.//media:content', namespaces) or \
                    item.find('.//{http://search.yahoo.com/mrss/}content')
    if media_content is not None:
        url = media_content.get('url')
        if url:
            return url

    # Try enclosure
    enclosure = item.find('enclosure')
    if enclosure is not None:
        enc_type = enclosure.get('type', '')
        if 'image' in enc_type:
            return enclosure.get('url')

    # Try media:thumbnail
    thumbnail = item.find('.//media:thumbnail', namespaces) or \
                item.find('.//{http://search.yahoo.com/mrss/}thumbnail')
    if thumbnail is not None:
        return thumbnail.get('url')

    return None


def parse_rss_feed(content, feed_url):
    """Parse RSS/Atom feed and extract items."""
    items = []

    namespaces = {
        'media': 'http://search.yahoo.com/mrss/',
        'dc': 'http://purl.org/dc/elements/1.1/',
        'content': 'http://purl.org/rss/1.0/modules/content/',
        'atom': 'http://www.w3.org/2005/Atom'
    }

    try:
        # Clean content
        content = content.strip()
        if content.startswith('\ufeff'):
            content = content[1:]

        root = ET.fromstring(content)

        # RSS 2.0
        for item in root.findall('.//item'):
            entry = {}

            title = item.find('title')
            entry['title'] = clean_html(title.text) if title is not None and title.text else ""

            link = item.find('link')
            entry['url'] = link.text.strip() if link is not None and link.text else ""

            # Description - try multiple sources
            desc = item.find('description')
            content_encoded = item.find('{http://purl.org/rss/1.0/modules/content/}encoded')

            if content_encoded is not None and content_encoded.text:
                entry['text'] = clean_html(content_encoded.text)
            elif desc is not None and desc.text:
                entry['text'] = clean_html(desc.text)
            else:
                entry['text'] = ""

            # Limit text length
            if len(entry['text']) > 5000:
                entry['text'] = entry['text'][:5000] + "..."

            pub_date = item.find('pubDate')
            entry['date'] = parse_date(pub_date.text) if pub_date is not None else None

            entry['image'] = extract_image_url(item, namespaces)

            if entry['url']:  # Only add if we have a URL
                items.append(entry)

        # Atom format
        for item in root.findall('.//{http://www.w3.org/2005/Atom}entry'):
            entry = {}

            title = item.find('{http://www.w3.org/2005/Atom}title')
            entry['title'] = clean_html(title.text) if title is not None and title.text else ""

            link = item.find('{http://www.w3.org/2005/Atom}link')
            entry['url'] = link.get('href', '') if link is not None else ""

            content_elem = item.find('{http://www.w3.org/2005/Atom}content')
            summary = item.find('{http://www.w3.org/2005/Atom}summary')

            if content_elem is not None and content_elem.text:
                entry['text'] = clean_html(content_elem.text)
            elif summary is not None and summary.text:
                entry['text'] = clean_html(summary.text)
            else:
                entry['text'] = ""

            if len(entry['text']) > 5000:
                entry['text'] = entry['text'][:5000] + "..."

            published = item.find('{http://www.w3.org/2005/Atom}published')
            updated = item.find('{http://www.w3.org/2005/Atom}updated')
            date_elem = published if published is not None else updated
            entry['date'] = parse_date(date_elem.text) if date_elem is not None else None

            entry['image'] = extract_image_url(item, namespaces)

            if entry['url']:
                items.append(entry)

    except ET.ParseError as e:
        print(f"    XML parse error: {e}")
    except Exception as e:
        print(f"    Error parsing feed: {e}")

    return items


def fetch_and_parse_feed(museum, session, existing_urls):
    """Fetch RSS feed and return new items."""
    rss_url = museum["field_7194"].replace("&amp;", "&")
    museum_name = museum["field_7191"]
    museum_id = museum["id"]

    new_items = []

    try:
        response = session.get(
            rss_url,
            timeout=TIMEOUT,
            headers={"User-Agent": USER_AGENT},
            allow_redirects=True
        )

        if response.status_code != 200:
            return museum_name, new_items, f"HTTP {response.status_code}"

        items = parse_rss_feed(response.text, rss_url)

        # Filter out existing items
        for item in items:
            if item['url'] not in existing_urls:
                item['museum_id'] = museum_id
                item['museum_name'] = museum_name
                new_items.append(item)

        return museum_name, new_items, None

    except requests.exceptions.Timeout:
        return museum_name, new_items, "Timeout"
    except Exception as e:
        return museum_name, new_items, str(e)[:50]


def ingest_all_feeds(museums, existing_urls, max_workers=MAX_WORKERS):
    """Fetch and parse all RSS feeds."""
    print(f"\nIngesting from {len(museums)} RSS feeds...")

    all_new_items = []
    errors = 0
    session = requests.Session()

    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        futures = {
            executor.submit(fetch_and_parse_feed, museum, session, existing_urls): museum
            for museum in museums
        }

        for i, future in enumerate(as_completed(futures), 1):
            museum_name, new_items, error = future.result()

            if error:
                print(f"  [{i}/{len(museums)}] {museum_name}: ERROR - {error}")
                errors += 1
            elif new_items:
                print(f"  [{i}/{len(museums)}] {museum_name}: {len(new_items)} new items")
                all_new_items.extend(new_items)
            else:
                if i % 20 == 0:
                    print(f"  [{i}/{len(museums)}] Processed... ({len(all_new_items)} new items found)")

    print(f"\nTotal new items found: {len(all_new_items)}")
    print(f"Errors: {errors}")

    return all_new_items


def insert_content_entries(items, dry_run=True):
    """Insert new items into Content Entries table."""
    if not items:
        print("\nNo new items to insert.")
        return

    if dry_run:
        print(f"\n=== DRY RUN - Would insert {len(items)} items ===\n")
        for item in items[:20]:
            date_str = item['date'].strftime("%Y-%m-%d") if item['date'] else "?"
            print(f"  [{date_str}] {item['museum_name']}")
            print(f"    Title: {item['title'][:60]}...")
            print(f"    URL: {item['url'][:60]}...")
        if len(items) > 20:
            print(f"  ... and {len(items) - 20} more")
        return

    print(f"\n=== Inserting {len(items)} items ===\n")

    success = 0
    failed = 0
    today = datetime.now().strftime("%Y-%m-%d")

    for i, item in enumerate(items, 1):
        row_data = {
            CONTENT_FIELDS["title"]: item['title'][:255] if item['title'] else "Untitled",
            CONTENT_FIELDS["museum_link"]: [item['museum_id']],
            CONTENT_FIELDS["source_type"]: "rss",
            CONTENT_FIELDS["source_url"]: item['url'],
            CONTENT_FIELDS["original_text"]: item['text'],
            CONTENT_FIELDS["ingested_date"]: today,
            CONTENT_FIELDS["status"]: "new",
        }

        if item['date']:
            row_data[CONTENT_FIELDS["published_date"]] = item['date'].strftime("%Y-%m-%d")

        if item['image']:
            row_data[CONTENT_FIELDS["image_url"]] = item['image']

        try:
            response = requests.post(
                f"{BASEROW_URL}/api/database/rows/table/{CONTENT_TABLE_ID}/",
                json=row_data,
                headers={
                    "Authorization": f"Token {BASEROW_TOKEN}",
                    "Content-Type": "application/json"
                }
            )
            response.raise_for_status()
            success += 1

            if i % 50 == 0:
                print(f"  Inserted {i}/{len(items)}...")

            time.sleep(0.05)  # Rate limiting

        except Exception as e:
            failed += 1
            print(f"  FAILED: {item['title'][:40]} - {e}")

    print(f"\nComplete: {success} inserted, {failed} failed")


def main():
    parser = argparse.ArgumentParser(description="Ingest RSS content into Baserow")
    parser.add_argument("--apply", action="store_true", help="Actually insert content")
    parser.add_argument("--limit", type=int, help="Limit number of museums to process")
    args = parser.parse_args()

    print("=" * 60)
    if args.apply:
        print("RSS CONTENT INGESTION")
    else:
        print("RSS CONTENT INGESTION - DRY RUN")
    print("=" * 60 + "\n")

    # Get active museums
    museums = get_active_museums(limit=args.limit)

    if not museums:
        print("No active museums found.")
        return

    # Get existing URLs to avoid duplicates
    existing_urls = get_existing_urls()

    # Ingest feeds
    new_items = ingest_all_feeds(museums, existing_urls)

    # Insert into Baserow
    insert_content_entries(new_items, dry_run=not args.apply)


if __name__ == "__main__":
    main()
