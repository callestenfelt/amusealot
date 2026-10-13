#!/usr/bin/env python3
"""
Process content entries with AI (Groq/Llama) for translation and summarization.

Usage:
    python process_content_ai.py              # Dry run
    python process_content_ai.py --apply      # Actually update Baserow
    python process_content_ai.py --limit 10   # Process only 10 entries
"""

import requests
import argparse
import time
import re

# Configuration
BASEROW_URL = "http://77.42.40.207"
BASEROW_TOKEN = "REDACTED"
CONTENT_TABLE_ID = 746

GROQ_API_KEY = "REDACTED"
GROQ_MODEL = "llama-3.3-70b-versatile"

# Field IDs for Content Entries table
FIELDS = {
    "title": "field_7210",
    "original_text": "field_7215",
    "english_summary": "field_7216",
    "status": "field_7220",
}

# Status option IDs (single_select field)
STATUS_NEW_ID = 3063       # "new" option
STATUS_PROCESSED_ID = 3064 # "reviewed" option (used as processed)

# Rate limiting for Groq free tier (30 req/min)
REQUESTS_PER_MINUTE = 5  # Stay well under limit
DELAY_BETWEEN_REQUESTS = 60 / REQUESTS_PER_MINUTE
MAX_RETRIES = 3


def get_new_entries(limit=None):
    """Get content entries with status='new'."""
    print("Fetching entries with status='new'...")

    entries = []
    page = 1

    while True:
        response = requests.get(
            f"{BASEROW_URL}/api/database/rows/table/{CONTENT_TABLE_ID}/",
            params={
                "filter__field_7220__single_select_equal": STATUS_NEW_ID,
                "size": 200,
                "page": page
            },
            headers={"Authorization": f"Token {BASEROW_TOKEN}"}
        )
        response.raise_for_status()
        data = response.json()

        entries.extend(data["results"])

        if not data["next"]:
            break
        page += 1

        if limit and len(entries) >= limit:
            entries = entries[:limit]
            break

    print(f"Found {len(entries)} entries to process")
    return entries


def process_with_groq(title, text):
    """Send text to Groq for translation and summarization."""

    # Combine title and text for context
    content = f"Title: {title}\n\nContent: {text}" if text else f"Title: {title}"

    # Truncate if too long (Llama context limit)
    if len(content) > 6000:
        content = content[:6000] + "..."

    prompt = f"""Translate the following museum content from Swedish (or other language) to English, then provide a concise summary (2-3 sentences max).

{content}

Respond in this exact format:
TRANSLATION: [Full English translation]
SUMMARY: [2-3 sentence summary in English]"""

    for attempt in range(MAX_RETRIES):
        try:
            response = requests.post(
                "https://api.groq.com/openai/v1/chat/completions",
                headers={
                    "Authorization": f"Bearer {GROQ_API_KEY}",
                    "Content-Type": "application/json"
                },
                json={
                    "model": GROQ_MODEL,
                    "messages": [{"role": "user", "content": prompt}],
                    "max_tokens": 1000,
                    "temperature": 0.3
                },
                timeout=30
            )

            # Handle rate limiting with retry
            if response.status_code == 429:
                if attempt < MAX_RETRIES - 1:
                    wait_time = (attempt + 1) * 30  # 10s, 20s, 30s
                    time.sleep(wait_time)
                    continue
                return None, "Rate limited"

            response.raise_for_status()

            result = response.json()
            ai_response = result["choices"][0]["message"]["content"]

            # Extract summary from response
            summary_match = re.search(r'SUMMARY:\s*(.+?)(?:\n\n|$)', ai_response, re.DOTALL)
            if summary_match:
                summary = summary_match.group(1).strip()
            else:
                # Fallback: use the whole response if format wasn't followed
                summary = ai_response[:500]

            return summary, None

        except requests.exceptions.Timeout:
            if attempt < MAX_RETRIES - 1:
                continue
            return None, "Timeout"
        except Exception as e:
            return None, str(e)[:100]

    return None, "Max retries exceeded"


def update_entry(entry_id, summary, dry_run=True, update_status=True):
    """Update entry in Baserow with summary and optionally status."""

    if dry_run:
        return True

    # First update the summary
    try:
        data = {FIELDS["english_summary"]: summary}

        # Try to update status if option exists
        if update_status:
            data[FIELDS["status"]] = STATUS_PROCESSED_ID

        response = requests.patch(
            f"{BASEROW_URL}/api/database/rows/table/{CONTENT_TABLE_ID}/{entry_id}/",
            headers={
                "Authorization": f"Token {BASEROW_TOKEN}",
                "Content-Type": "application/json"
            },
            json=data
        )

        # If status update fails, try without status
        if response.status_code == 400 and update_status:
            data = {FIELDS["english_summary"]: summary}
            response = requests.patch(
                f"{BASEROW_URL}/api/database/rows/table/{CONTENT_TABLE_ID}/{entry_id}/",
                headers={
                    "Authorization": f"Token {BASEROW_TOKEN}",
                    "Content-Type": "application/json"
                },
                json=data
            )

        response.raise_for_status()
        return True
    except Exception as e:
        print(f"    Failed to update: {e}")
        return False


def main():
    parser = argparse.ArgumentParser(description="Process content with AI")
    parser.add_argument("--apply", action="store_true", help="Actually update Baserow")
    parser.add_argument("--limit", type=int, help="Limit number of entries to process")
    args = parser.parse_args()

    print("=" * 60)
    if args.apply:
        print("AI CONTENT PROCESSING")
    else:
        print("AI CONTENT PROCESSING - DRY RUN")
    print("=" * 60 + "\n")

    # Get entries to process
    entries = get_new_entries(limit=args.limit)

    if not entries:
        print("No entries to process.")
        return

    print(f"\nProcessing {len(entries)} entries...")
    print(f"Rate limit: {REQUESTS_PER_MINUTE} requests/minute\n")

    success = 0
    failed = 0

    for i, entry in enumerate(entries, 1):
        entry_id = entry["id"]
        title = entry.get(FIELDS["title"], "")
        text = entry.get(FIELDS["original_text"], "")

        # Skip if no content
        if not title and not text:
            print(f"  [{i}/{len(entries)}] ID {entry_id}: SKIP (no content)")
            continue

        # Process with AI
        summary, error = process_with_groq(title, text)

        if error:
            print(f"  [{i}/{len(entries)}] {title[:40]}... ERROR: {error}")
            failed += 1
        else:
            if args.apply:
                if update_entry(entry_id, summary, dry_run=False):
                    print(f"  [{i}/{len(entries)}] {title[:40]}... OK")
                    success += 1
                else:
                    failed += 1
            else:
                print(f"  [{i}/{len(entries)}] {title[:40]}...")
                print(f"    Summary: {summary[:100]}...")
                success += 1

        # Rate limiting
        if i < len(entries):
            time.sleep(DELAY_BETWEEN_REQUESTS)

    print(f"\n{'=' * 60}")
    print(f"COMPLETE: {success} processed, {failed} failed")
    print("=" * 60)


if __name__ == "__main__":
    main()
